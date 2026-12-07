"""V28 offline research-only candidate revalidation.

The close of a one-second candle is a price proxy, not a broker entry or
settlement price. No network, alerts, orders, or production signal outputs.
Thresholds are hypotheses to evaluate, not probabilities of success.
"""
from dataclasses import dataclass
import math

import pandas as pd

from indicators import calculate_indicators
from strategy import analyze_market
from iq_mcp_feed import IQMarketDataError, _utc, closed_candles, market_for
from iq_mcp_monitor import ScanResult

MAX_CANDIDATE_AGE = 120
MAX_PROXY_AGE = 4
MAX_MOVE_ATR = 0.25
MIN_SCORE = 82.0


@dataclass(frozen=True)
class Candidate:
    market: object
    direction: str
    score: float
    created_at: pd.Timestamp
    reference_price: float
    atr: float


@dataclass(frozen=True)
class Revalidation:
    status: str
    reason: str
    mode: str = "SIMULATION_ONLY"
    settlement_verified: bool = False


def _frame(market, frame, size, now, minimum):
    if not isinstance(frame, pd.DataFrame):
        raise IQMarketDataError("Histórico ausente.")
    if (frame.attrs.get("source") != "iq_mcp_fixture"
            or frame.attrs.get("product") != market.product
            or frame.attrs.get("asset_id") != market.asset_id
            or frame.attrs.get("asset") != market.name
            or frame.attrs.get("candle_seconds") != size
            or frame.attrs.get("settlement_verified") is not False):
        raise IQMarketDataError("Origem dos dados não confirmada.")
    if not isinstance(frame.index, pd.DatetimeIndex) or frame.index.tz is None:
        raise IQMarketDataError("Horário do histórico inválido.")
    if not {"open", "high", "low", "close"} <= set(frame.columns):
        raise IQMarketDataError("OHLC ausente.")
    width = pd.Timedelta(seconds=size)
    payload = {"candles": [
        {"from": ts.isoformat(), "to": (ts+width).isoformat(),
         "open": row["open"], "max": row["high"],
         "min": row["low"], "close": row["close"]}
        for ts,row in frame.iterrows()
    ]}
    return closed_candles(payload, size=size, now=now, min_count=minimum)


def _analysis(pair, now):
    if type(pair) is not ScanResult or pair.status != "PAIR_VALIDATED":
        raise IQMarketDataError("Par M1/M5 não validado.")
    market = market_for(pair.market.product, pair.market.name)
    if pair.market != market:
        raise IQMarketDataError("Ativo não confirmado.")
    m1 = calculate_indicators(_frame(market, pair.m1, 60, now, 30))
    m5 = calculate_indicators(_frame(market, pair.m5, 300, now, 30))
    result = analyze_market(m1,m5)
    atr = float(m1.iloc[-1]["ATR"])
    price = float(m1.iloc[-1]["close"])
    score = result.get("score")
    if (type(score) not in (int,float) or not math.isfinite(score)
            or not 0 <= score <= 100 or not math.isfinite(atr) or atr <= 0):
        raise IQMarketDataError("Indicadores inválidos.")
    return market, result.get("signal"), float(score), price, atr


def prepare_candidate(pair, *, now):
    """Create a simulated research candidate only when strict rules agree."""
    reference = _utc(now)
    market, direction, score, price, atr = _analysis(pair, reference)
    if direction not in ("CALL","PUT") or score < MIN_SCORE:
        return None
    return Candidate(market,direction,score,reference,price,atr)


def revalidate_candidate(candidate, pair, seconds_frame, *, now):
    """Fail closed if the simulated candidate can no longer be validated.

    The caller must obtain a new market-state check and history pair from the
    offline monitor and a separate uncached one-second sample. The timestamp
    checks here cannot establish broker execution or settlement equivalence.
    """
    try:
        reference = _utc(now)
        if type(candidate) is not Candidate or candidate.direction not in ("CALL","PUT"):
            return Revalidation("CANCELLED","CANDIDATE_INVALID")
        created = _utc(candidate.created_at)
        elapsed = (reference-created).total_seconds()
        if not 0 < elapsed <= MAX_CANDIDATE_AGE:
            return Revalidation("CANCELLED","CANDIDATE_EXPIRED")
        if (not math.isfinite(candidate.score) or not MIN_SCORE <= candidate.score <= 100
                or not math.isfinite(candidate.reference_price) or candidate.reference_price <= 0
                or not math.isfinite(candidate.atr) or candidate.atr <= 0):
            return Revalidation("CANCELLED","CANDIDATE_INVALID")
        market, direction, score, _, atr = _analysis(pair, reference)
        if market != candidate.market:
            return Revalidation("CANCELLED","MARKET_MISMATCH")
        if direction != candidate.direction or score < MIN_SCORE:
            return Revalidation("CANCELLED","CONFLUENCE_LOST")
        if not isinstance(seconds_frame,pd.DataFrame) or seconds_frame.attrs.get("cache_hit") is not False:
            return Revalidation("CANCELLED","FRESH_PROXY_REQUIRED")
        second = _frame(market,seconds_frame,1,reference,1)
        proxy_time = second.index[-1]+pd.Timedelta(seconds=1)
        if proxy_time <= created or (reference-proxy_time).total_seconds() > MAX_PROXY_AGE:
            return Revalidation("CANCELLED","PROXY_EXPIRED")
        price = float(second.iloc[-1]["close"])
        if abs(price-candidate.reference_price) > MAX_MOVE_ATR*min(candidate.atr,atr):
            return Revalidation("CANCELLED","PRICE_MOVED")
        return Revalidation("SIMULATED_VALIDATION","RULES_AGREE")
    except (IQMarketDataError, ValueError, TypeError, AttributeError, OverflowError, KeyError, IndexError):
        return Revalidation("CANCELLED","DATA_INVALID")
