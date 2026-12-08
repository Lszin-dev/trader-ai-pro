"""Prospective quality hypotheses, observation only; no orders or alerts.

Frozen on 2026-12-08. Compare with baseline using future observations.
A current source quote is a proxy, not IQ Option settlement.
"""
import math
import pandas as pd
from indicators import calculate_indicators
from reliability import validate_ohlc, closed_five_minute

VERSION = "quality-hypotheses-v1"


def study_quality(frame, direction, observed_at, quote, reversal, extension, expiry):
    result = {"version": VERSION, "state": "unavailable", "eligible": None,
              "expiry_minutes": expiry, "broker_verified": False}
    try:
        if direction not in ("CALL", "PUT") or expiry not in (1, 5):
            return result
        now = pd.Timestamp(observed_at)
        if now.tzinfo is None or pd.isna(now):
            return result
        data = validate_ohlc(frame)
        data = data.loc[data.index + pd.Timedelta(minutes=1) <= now]
        expected_end = (now-pd.Timedelta(seconds=2)).floor("min")
        if len(data)<150 or data.index[-1]+pd.Timedelta(minutes=1)!=expected_end:
            return result
        # 30 full consecutive M5 bars plus the current partial interval.
        m5 = closed_five_minute(data)
        if len(m5)<30 or not (m5.index[-30:][1:]-m5.index[-30:][:-1]
                                ==pd.Timedelta(minutes=5)).all():
            return result
        if not (data.index[-30:][1:]-data.index[-30:][:-1]
                ==pd.Timedelta(minutes=1)).all():
            return result
        bars = calculate_indicators(data)
        close, atr = float(bars.close.iloc[-1]), float(bars.ATR.iloc[-1])
        if not all(math.isfinite(x) and x>0 for x in (close,atr)):
            return result
        if not isinstance(quote,dict) or quote.get("valid") is not True or quote.get("cached") or quote.get("provider")!="twelvedata":
            return result
        stamp = pd.Timestamp(quote["quote_timestamp"])
        price = float(quote["price"])
        if stamp.tzinfo is None or pd.isna(stamp) or not expected_end<=stamp<=now or (now-stamp).total_seconds()>10 or not math.isfinite(price) or price<=0:
            return result
        move = (price-close)*(1 if direction=="CALL" else -1)/atr
        checks = {"fresh_quote":True, "latest_closed_bar":True,
                  "directional_move_in_range":0<=move<=0.5}
        if expiry == 5:
            if reversal.get("state")!="observed" or extension.get("state")!="observed":
                return result
            checks.update(reversal_guard=reversal.get("eligible") is True,
                          extension_guard=extension.get("eligible") is True)
        return dict(result,state="observed",eligible=all(checks.values()),
                    checks=checks,quote_move_atr=round(move,6),
                    quote_age_seconds=(now-stamp).total_seconds())
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, OverflowError):
        return result
