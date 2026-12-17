"""Prospective quality hypotheses, observation only; no orders or alerts.

Frozen on 2026-12-08. Compare with baseline using future observations.
A current source quote is a proxy, not IQ Option settlement.
"""
import math
import pandas as pd
from indicators import calculate_indicators
from reliability import validate_ohlc, closed_five_minute

VERSION = "quality-hypotheses-v1"


def observe_fetch_freshness(frame, started_at, completed_at):
    """Measure the candle gap at fetch boundaries; diagnostic only, no extra calls."""
    try:
        start, end = pd.Timestamp(started_at), pd.Timestamp(completed_at)
        if start.tzinfo is None or end.tzinfo is None or pd.isna(start) or pd.isna(end) or end < start:
            raise ValueError("invalid fetch timestamps")
        idx = frame.index
        if (not isinstance(idx, pd.DatetimeIndex) or idx.tz is None or idx.empty
                or idx.hasnans or not idx.is_monotonic_increasing or not idx.is_unique):
            raise ValueError("invalid candle timestamps")
        latest = idx[-1]+pd.Timedelta(minutes=1)
        expected_start = (start-pd.Timedelta(seconds=2)).floor("min")
        expected_end = (end-pd.Timedelta(seconds=2)).floor("min")
        return {"state":"observed", "broker_verified":False,
                "fetch_duration_seconds":(end-start).total_seconds(),
                "latest_close":latest.isoformat(),
                "lag_at_fetch_start_seconds":(expected_start-latest).total_seconds(),
                "lag_at_fetch_end_seconds":(expected_end-latest).total_seconds(),
                "age_at_fetch_end_seconds":(end-latest).total_seconds()}
    except (AttributeError, ValueError, TypeError, IndexError, OverflowError):
        return {"state":"unavailable", "broker_verified":False}


def study_quality(frame, direction, observed_at, quote, reversal, extension, expiry):
    result = {"version": VERSION, "state": "unavailable", "eligible": None,
              "expiry_minutes": expiry, "broker_verified": False}
    def unavailable(reason):
        return dict(result,reason=reason)
    try:
        if direction not in ("CALL", "PUT") or expiry not in (1, 5):
            return unavailable("INVALID_DIRECTION_OR_EXPIRY")
        now = pd.Timestamp(observed_at)
        if now.tzinfo is None or pd.isna(now):
            return unavailable("INVALID_OBSERVATION_TIME")
        data = validate_ohlc(frame)
        data = data.loc[data.index + pd.Timedelta(minutes=1) <= now]
        expected_end = (now-pd.Timedelta(seconds=2)).floor("min")
        if len(data)<150:
            return unavailable("INSUFFICIENT_M1_HISTORY")
        latest_end = data.index[-1]+pd.Timedelta(minutes=1)
        # Explain unavailable measurements without accepting an older candle.
        result.update(expected_m1_close=expected_end.isoformat(),
                      actual_m1_close=latest_end.isoformat(),
                      candle_close_lag_seconds=(expected_end-latest_end).total_seconds(),
                      candle_age_seconds=(now-latest_end).total_seconds())
        if latest_end!=expected_end:
            return unavailable("M1_CLOSE_TIME_MISMATCH")
        # 30 full consecutive M5 bars plus the current partial interval.
        m5 = closed_five_minute(data)
        if len(m5)<30 or not (m5.index[-30:][1:]-m5.index[-30:][:-1]
                                ==pd.Timedelta(minutes=5)).all():
            return unavailable("INSUFFICIENT_OR_GAPPED_M5_HISTORY")
        if not (data.index[-30:][1:]-data.index[-30:][:-1]
                ==pd.Timedelta(minutes=1)).all():
            return unavailable("M1_HISTORY_GAP")
        bars = calculate_indicators(data)
        close, atr = float(bars.close.iloc[-1]), float(bars.ATR.iloc[-1])
        if not all(math.isfinite(x) and x>0 for x in (close,atr)):
            return unavailable("INVALID_ATR_OR_CLOSE")
        if not isinstance(quote,dict) or quote.get("valid") is not True:
            return unavailable("QUOTE_MISSING_OR_INVALID")
        if quote.get("cached"):
            return unavailable("QUOTE_CACHED")
        if quote.get("provider")!="twelvedata":
            return unavailable("QUOTE_WRONG_SOURCE")
        stamp = pd.Timestamp(quote["quote_timestamp"])
        price = float(quote["price"])
        if stamp.tzinfo is None or pd.isna(stamp):
            return unavailable("QUOTE_INVALID_TIME")
        if not expected_end<=stamp<=now:
            return unavailable("QUOTE_OUTSIDE_WINDOW")
        if (now-stamp).total_seconds()>10:
            return unavailable("QUOTE_STALE")
        if not math.isfinite(price) or price<=0:
            return unavailable("QUOTE_INVALID_PRICE")
        move = (price-close)*(1 if direction=="CALL" else -1)/atr
        checks = {"fresh_quote":True, "latest_closed_bar":True,
                  "directional_move_in_range":0<=move<=0.5}
        if expiry == 5:
            if reversal.get("state")!="observed":
                return unavailable("REVERSAL_DIAGNOSTIC_MISSING")
            if extension.get("state")!="observed":
                return unavailable("EXTENSION_DIAGNOSTIC_MISSING")
            checks.update(reversal_guard=reversal.get("eligible") is True,
                          extension_guard=extension.get("eligible") is True)
        return dict(result,state="observed",eligible=all(checks.values()),
                    reason="CHECKS_PASSED" if all(checks.values()) else "CHECKS_NOT_PASSED",
                    checks=checks,quote_move_atr=round(move,6),
                    quote_age_seconds=(now-stamp).total_seconds())
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, OverflowError):
        return unavailable("INVALID_INPUT")
