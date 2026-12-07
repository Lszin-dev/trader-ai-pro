"""V28 in-memory cache for already validated, closed synthetic candles.

Never stores forming candles, credentials, quotes, or market-open status.
Cache lifetime is confined to one simulated client session.
"""
from collections import OrderedDict
from copy import deepcopy

import pandas as pd

from iq_mcp_feed import IQMarketDataError, _utc, closed_candles, market_for


class ClosedCandleCache:
    def __init__(self, capacity=12):
        if type(capacity) is not int or not 1 <= capacity <= 100:
            raise ValueError("Capacidade inválida.")
        self._capacity = capacity
        self._entries = OrderedDict()

    def clear(self):
        self._entries.clear()

    @staticmethod
    def _key(market, size, count):
        canonical = market_for(market.product, market.name)
        if (canonical != market or type(size) is not int or size not in (60, 300)
                or type(count) is not int or not 1 <= count <= 1000):
            raise IQMarketDataError("Chave de cache inválida.")
        return (market.product, market.asset_id, size, count)

    def get(self, market, *, size, count, min_count, now):
        if size == 1:
            return None
        key = self._key(market, size, count)
        entry = self._entries.get(key)
        if entry is None:
            return None
        reference = _utc(now)
        saved, payload = entry
        # Only reuse within the same expected closed-candle boundary.
        cutoff = reference - pd.Timedelta(seconds=2)
        if reference < saved or cutoff.floor(f"{size}s") != (
                saved - pd.Timedelta(seconds=2)).floor(f"{size}s"):
            self._entries.pop(key, None)
            return None
        try:
            frame = closed_candles(deepcopy(payload), size=size,
                                   now=reference, min_count=min_count)
        except IQMarketDataError:
            self._entries.pop(key, None)
            return None
        self._entries.move_to_end(key)
        return frame

    def put(self, market, frame, *, size, count, min_count, now):
        if size == 1:
            return
        key = self._key(market, size, count)
        reference = _utc(now)
        # Convert ONLY previously validated, closed candles into an independent
        # snapshot. A candle which was forming at fetch time is never promoted.
        if (frame.attrs.get("source") != "iq_mcp_fixture"
                or frame.attrs.get("candle_seconds") != size
                or frame.attrs.get("product") != market.product
                or frame.attrs.get("asset_id") != market.asset_id
                or frame.attrs.get("asset") != market.name
                or frame.attrs.get("settlement_verified") is not False):
            raise IQMarketDataError("Origem do cache não confirmada.")
        if len(frame) > count:
            raise IQMarketDataError("Quantidade excede solicitação.")
        width = pd.Timedelta(seconds=size)
        payload = {"candles": [
            {"from": ts.isoformat(), "to": (ts + width).isoformat(),
             "open": float(row.open), "max": float(row.high),
             "min": float(row.low), "close": float(row.close)}
            for ts, row in frame.iterrows()
        ]}
        checked = closed_candles(payload, size=size, now=reference,
                                 min_count=min_count)
        if len(checked) != len(frame):
            raise IQMarketDataError("Cache contém candle não confirmado.")
        self._entries[key] = (reference, deepcopy(payload))
        self._entries.move_to_end(key)
        while len(self._entries) > self._capacity:
            self._entries.popitem(last=False)
