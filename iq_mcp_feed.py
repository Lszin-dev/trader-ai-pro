"""V28: offline-only IQ MCP market data validation.

No network client, credentials, trading, scheduler, or automatic fallback.
Synthetic fixtures are the only data source in this development stage.
The candle close is not a broker settlement price.
"""
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
import math
import threading
import time

import pandas as pd


class IQMarketDataError(ValueError):
    """Fail closed when a market data prerequisite is not satisfied."""


@dataclass(frozen=True)
class Market:
    product: str
    asset_id: int
    name: str


# Explicit product-specific identifiers verified by the private IQ LAB.
# Never infer OTC from Forex or substitute an asset in a different product.
MARKETS = {
    ("digital", "EUR/USD"): Market("digital", 1861, "EUR/USD"),
    ("digital", "EUR/USD (OTC)"): Market("digital", 76, "EUR/USD (OTC)"),
    ("forex", "EUR/USD"): Market("forex", 1, "EUR/USD"),
}


def market_for(product, name):
    try:
        return MARKETS[(product, name)]
    except (KeyError, TypeError):
        raise IQMarketDataError("Produto ou ativo não validado.") from None


def require_open(market, assets):
    """Validate exact asset identity and explicit open state from list_assets."""
    if not isinstance(assets, list):
        raise IQMarketDataError("Lista de ativos inválida.")
    rows = [r for r in assets if isinstance(r, dict)
            and type(r.get("asset_id", r.get("id"))) is int
            and r.get("asset_id", r.get("id")) == market.asset_id]
    if len(rows) != 1 or rows[0].get("name") != market.name:
        raise IQMarketDataError("Identidade do ativo não confirmada.")
    if rows[0].get("is_open") is not True:
        raise IQMarketDataError("Mercado fechado ou estado desconhecido.")


def _utc(value):
    if not isinstance(value, (str, datetime, pd.Timestamp)):
        raise IQMarketDataError("Horário inválido.")
    try:
        ts = pd.Timestamp(value)
        if pd.isna(ts) or ts.tzinfo is None:
            raise ValueError
        return ts.tz_convert("UTC")
    except (TypeError, ValueError, OverflowError):
        raise IQMarketDataError("Horário inválido ou sem fuso.") from None


def _price(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise IQMarketDataError("Preço inválido.")
    try:
        value = float(value)
    except (ValueError, OverflowError):
        raise IQMarketDataError("Preço inválido.") from None
    if not math.isfinite(value) or value <= 0:
        raise IQMarketDataError("Preço inválido.")
    return value


def closed_candles(payload, *, size, now, min_count=30, close_grace=2,
                   max_age_seconds=None):
    """Normalize synthetic get_candles fixtures to UTC-indexed OHLC.

    Ignore forming candles; reject malformed, duplicate or future bars.
    Require the latest minimum history to be contiguous and current.
    A two-second grace is used to avoid treating a just-closed bar as final.
    """
    if type(size) is not int or size not in (1, 60, 300):
        raise IQMarketDataError("Timeframe não suportado.")
    if type(min_count) is not int or not 1 <= min_count <= 1000:
        raise IQMarketDataError("Quantidade mínima inválida.")
    if type(close_grace) is not int or not 0 <= close_grace <= 5:
        raise IQMarketDataError("Margem de fechamento inválida.")
    if max_age_seconds is None:
        max_age_seconds = size + close_grace + 5
    if (type(max_age_seconds) is not int or
            not close_grace <= max_age_seconds <= size + 30):
        raise IQMarketDataError("Limite de atualização inválido.")
    reference = _utc(now)
    cutoff = reference - pd.Timedelta(seconds=close_grace)
    rows = payload.get("candles") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not 1 <= len(rows) <= 1000:
        raise IQMarketDataError("Lista de candles inválida.")
    records, seen = [], set()
    width = pd.Timedelta(seconds=size)
    for row in rows:
        if not isinstance(row, dict):
            raise IQMarketDataError("Candle inválido.")
        start, end = _utc(row.get("from")), _utc(row.get("to"))
        if start in seen:
            raise IQMarketDataError("Candle duplicado.")
        seen.add(start)
        if end - start != width or start.value % (size * 10**9):
            raise IQMarketDataError("Candle desalinhado.")
        if start > reference:
            raise IQMarketDataError("Candle começa no futuro.")
        o, h, l, c = (_price(row.get(k)) for k in ("open", "max", "min", "close"))
        if not l <= min(o, c) <= max(o, c) <= h:
            raise IQMarketDataError("OHLC inconsistente.")
        if end <= cutoff:
            records.append((start, o, h, l, c))
    frame = pd.DataFrame(records, columns=["time", "open", "high", "low", "close"])
    if len(frame) < min_count:
        raise IQMarketDataError("Histórico fechado insuficiente.")
    frame = frame.set_index("time").sort_index()
    tail = frame.tail(min_count)
    if any(delta != width for delta in tail.index[1:] - tail.index[:-1]):
        raise IQMarketDataError("Lacuna nos candles recentes.")
    age = (reference - (frame.index[-1] + width)).total_seconds()
    if age > max_age_seconds:
        raise IQMarketDataError("Último candle fechado desatualizado.")
    expected_end = cutoff.floor(f"{size}s")
    if frame.index[-1] + width != expected_end:
        raise IQMarketDataError("Candle fechado mais recente ausente.")
    if size != 1 and min_count >= 5:
        last = frame.tail(5)
        if last["close"].nunique() == 1 and (last["high"] == last["low"]).all():
            raise IQMarketDataError("Feed sem movimentação recente.")
    # Do not expose older data before the most recent discontinuity.
    breaks = frame.index[1:] - frame.index[:-1] != width
    positions = [i + 1 for i, broken in enumerate(breaks) if broken]
    if positions:
        frame = frame.iloc[positions[-1]:]
    frame.attrs.update(source="iq_mcp_fixture", candle_seconds=size,
                       settlement_verified=False)
    return frame


class SharedReadBudget:
    """Local, thread-safe rolling budget; no account-wide guarantee.

    All product reads must share one instance. There is no live transport.
    The conservative default reserves half the declared 60/min capacity.
    """
    def __init__(self, limit=30, clock=time.monotonic):
        if type(limit) is not int or not 1 <= limit <= 30:
            raise ValueError("Limite experimental deve estar entre 1 e 30.")
        self.limit = limit
        self._clock = clock
        self._reads = deque()
        self._lock = threading.Lock()

    def reserve(self):
        with self._lock:
            now = self._clock()
            if self._reads and now < self._reads[-1]:
                raise IQMarketDataError("Relógio monotônico inconsistente.")
            while self._reads and now - self._reads[0] >= 60:
                self._reads.popleft()
            if len(self._reads) >= self.limit:
                raise IQMarketDataError("Orçamento de leitura esgotado.")
            self._reads.append(now)


def fixture_market_data(product, name, assets, payload, *, size, now, min_count=30):
    """Offline fixture entrypoint; does not accept any network client or token."""
    market = market_for(product, name)
    require_open(market, assets)
    frame = closed_candles(payload, size=size, now=now, min_count=min_count)
    frame.attrs.update(product=product, asset_id=market.asset_id, asset=market.name)
    return frame
