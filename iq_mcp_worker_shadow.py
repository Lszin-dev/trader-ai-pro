"""Offline worker-cycle contract for IQ chart readiness.

Accepts only the existing scripted monitor. No network, scheduling, credentials,
database writes, Telegram delivery, signal generation or order execution.
A validated pair means fresh chart fixtures only, never a broker result.
"""
import math
import pandas as pd
from indicators import calculate_indicators
from iq_mcp_feed import IQMarketDataError, _utc, market_for
from iq_mcp_monitor import OfflineMarketMonitor
from iq_mcp_revalidation import _frame

REQUIRED = ("EMA9", "EMA21", "RSI", "MACD", "MACD_SIGNAL", "ATR")
STATUSES = frozenset(("PAIR_VALIDATED", "HEALTH_COOLDOWN",
    "DISCOVERY_UNAVAILABLE", "NOT_CONFIRMED_OPEN", "DEFERRED",
    "DATA_UNAVAILABLE", "PRODUCT_CYCLE_INVALID"))


def _readiness(market, frame, size, now):
    clean = _frame(market, frame, size, now, 30)
    data = calculate_indicators(clean)
    last = data.iloc[-1]
    values = {key: float(last[key]) for key in REQUIRED}
    if (not all(math.isfinite(v) for v in values.values())
            or values["ATR"] <= 0 or not 0 <= values["RSI"] <= 100):
        raise IQMarketDataError("Indicadores incompletos.")
    return {"closed_count": len(clean),
            "last_closed_at_utc": (clean.index[-1] +
                                   pd.Timedelta(seconds=size)).isoformat(),
            "indicators_complete": True}


def observation_cycle(monitor, *, now):
    """One explicitly invoked offline cycle with a JSON-safe status report."""
    if type(monitor) is not OfflineMarketMonitor:
        raise IQMarketDataError("Somente monitor simulado.")
    reference = _utc(now)
    report = monitor.scan(now=reference, count=120, min_count=30)
    if report.mode != "SIMULATION_ONLY":
        raise IQMarketDataError("Modo bloqueado.")
    rows = []
    failed_products = set()
    seen = set()
    for pair in report.results:
        market = market_for(pair.market.product, pair.market.name)
        if pair.market != market or market in seen or pair.status not in STATUSES:
            raise IQMarketDataError("Relatório inconsistente.")
        seen.add(market)
        row = {"product": market.product, "asset": market.name,
               "asset_id": market.asset_id, "status": pair.status,
               "m1": None, "m5": None}
        if pair.status == "PAIR_VALIDATED":
            try:
                m1 = _readiness(market, pair.m1, 60, reference)
                m5 = _readiness(market, pair.m5, 300, reference)
                row.update(status="INDICATORS_READY", m1=m1, m5=m5)
            except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError):
                failed_products.add(market.product)
                row["status"] = "INDICATORS_UNAVAILABLE"
        rows.append(row)
    for row in rows:
        if row["product"] in failed_products and row["status"] == "INDICATORS_READY":
            row.update(status="PRODUCT_CYCLE_INVALID", m1=None, m5=None)
    return {"version": "iq-offline-worker-cycle-v1", "mode": "SIMULATION_ONLY",
            "as_of": reference.isoformat(), "markets": rows,
            "ready_count": sum(r["status"] == "INDICATORS_READY" for r in rows),
            "signals_enabled": False, "settlement_verified": False,
            "live_transport_enabled": False, "delivery_enabled": False}
