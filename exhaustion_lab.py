"""Frozen pre-entry diagnostics only. Never change eligibility, orders or scores."""
import pandas as pd
from reliability import validate_ohlc
from reversal_lab import reversal_features

KEY = "exhaustion_v1"
MIN = pd.Timedelta(minutes=1)


def observe(row, frame):
    missing = dict(state="unavailable", broker_verified=False, training_allowed=False)
    try:
        if (row["provider"] != "twelvedata" or row["ativo"] != "FOREX:EURUSD"
                or row["status"] != "PENDENTE" or row["direction"] not in ("CALL", "PUT")
                or row["expiration_minutes"] not in (1, 5)):
            return missing
        candle, now, entry = [pd.Timestamp(row[k]).tz_convert("UTC")
                              for k in ("candle_time", "observed_at", "entry_at")]
        if entry != now.floor("min")+MIN or not 0 <= (now-candle-MIN).total_seconds() <= 150:
            return missing
        # Never substitute revised/future bars at settlement.
        bars = validate_ohlc(frame.loc[frame.index <= candle].tail(250))
        if len(bars) < 30 or bars.index[-1] != candle or not (
                bars.index[-30:].to_series().diff().iloc[1:] == MIN).all():
            return missing
        side = row["direction"]
        guard = reversal_features(bars, side, now)
        if guard["state"] != "observed":
            return missing
        sign = 1 if side == "CALL" else -1
        steps = [round(sign * float(x)*10000, 6) for x in bars.close.diff().tail(4)]
        bodies = (bars.close-bars.open).tail(4)*sign
        # Consecutive bodies ending at the exact decision candle. Cap at 10.
        streak = 0
        for body in reversed(((bars.close-bars.open).tail(10)*sign).tolist()):
            if body <= 0:
                break
            streak += 1
        aligned = int((bodies > 0).sum())
        run = sum(x > 0 for x in steps) >= 3 or aligned >= 3
        fading = steps[-3] > steps[-2] > steps[-1] > 0
        reversal = steps[-1] <= 0 or bool(bodies.iloc[-1] < 0)
        rejection = guard["adverse_wick_ratio"] > .5
        stretched = guard["extension_ema9_atr"] > 1 and guard["histogram_change_atr"] < 0
        age = (now-candle-MIN).total_seconds()
        return dict(state="observed", closed_at=guard["closed_at"],
                    age_seconds=age, stale=age >= 60, aligned_bodies=aligned,
                    consecutive_bodies_capped_10=streak,
                    signed_steps_pips=steps, run=run, fading=fading,
                    reversal=reversal, rejection=rejection, stretched=stretched,
                    extension_atr=guard["extension_ema9_atr"],
                    histogram_change_atr=guard["histogram_change_atr"],
                    would_skip=run and (fading or reversal or rejection or stretched),
                    broker_verified=False, training_allowed=False)
    except (KeyError, TypeError, ValueError, AttributeError, ArithmeticError, IndexError):
        return missing


def record_with_context(rows, frame, recorder):
    """Annotate each prospective baseline from its own frame, never from another model."""
    for row in rows:
        try:
            if (row.get("status") != "PENDENTE" or row.get("ativo") != "FOREX:EURUSD"
                    or row.get("provider") != "twelvedata" or row.get("expiration_minutes") != 1
                    or KEY in (row.get("features") or {})):
                continue
            result = observe(row, frame)
            row["features"] = dict(row.get("features") or {}, **{KEY: result})
        except Exception:
            # Optional diagnostics cannot suppress the original write.
            continue
    return recorder(rows)
