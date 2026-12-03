"""Prospective timing/exhaustion hypothesis; research only, never a live gate."""
import math
import pandas as pd
from indicators import calculate_indicators

VERSION = "reversal-guard-v1"

def reversal_features(frame, direction, observed_at, quote=None):
    """Fixed symmetric hypothesis. Only use closed bars available before entry."""
    unavailable = {"version":VERSION,"state":"unavailable","eligible":False,"quote_state":"unavailable"}
    if direction not in ("CALL","PUT") or len(frame)<30:
        return unavailable
    try:
        current=pd.Timestamp(observed_at)
        if current.tzinfo is None or frame.index.tz is None:
            return unavailable
        closed=frame.loc[frame.index+pd.Timedelta(minutes=1)<=current]
        if len(closed)<30 or not closed.index.is_unique or not closed.index.is_monotonic_increasing:
            return unavailable
        tail=closed.index[-4:]
        if not all((tail[i]-tail[i-1])==pd.Timedelta(minutes=1) for i in range(1,4)):
            return unavailable
        last_end=closed.index[-1]+pd.Timedelta(minutes=1)
        if not 0 <= (current-last_end).total_seconds() <= 150:
            return unavailable
        bars=calculate_indicators(closed)
        a,b=bars.iloc[-1],bars.iloc[-2]
        o,h,l,c,prev,ema,atr,macd,signal,prev_macd,prev_signal=map(float,(
            a["open"],a["high"],a["low"],a["close"],b["close"],a["EMA9"],a["ATR"],
            a["MACD"],a["MACD_SIGNAL"],b["MACD"],b["MACD_SIGNAL"]))
        if not all(math.isfinite(v) for v in (o,h,l,c,prev,ema,atr,macd,signal,prev_macd,prev_signal)) or atr<=0 or h<max(o,c) or l>min(o,c) or h<=l or min(o,h,l,c,prev,ema)<=0:
            return unavailable
        sign=1 if direction=="CALL" else -1
        adverse_wick=(h-max(o,c)) if sign==1 else (min(o,c)-l)
        movement=sign*(c-prev)/atr
        hist_change=sign*((macd-signal)-(prev_macd-prev_signal))/atr
        extension=sign*(c-ema)/atr
        wick_ratio=adverse_wick/(h-l)
        conditions={"last_close_continues":movement>0,
                    "histogram_not_weakening":hist_change>=0,
                    "not_overextended":0<=extension<=1,
                    "no_large_rejection_wick":wick_ratio<=0.5}
        result={"version":VERSION,"state":"observed","eligible":all(conditions.values()),
                "checks":conditions,"momentum_1m_atr":round(movement,5),
                "histogram_change_atr":round(hist_change,6),"extension_ema9_atr":round(extension,5),
                "adverse_wick_ratio":round(wick_ratio,5),"closed_at":last_end.isoformat(),
                "quote_state":"unavailable","quote_aligned":None}
        if quote and quote.get("valid") is True and quote.get("provider")=="twelvedata":
            try:
                stamp=pd.Timestamp(quote["quote_timestamp"])
                price=float(quote["price"])
                if stamp.tzinfo is not None and last_end<=stamp<=current and (current-stamp).total_seconds()<=15 and math.isfinite(price) and price>0:
                    delta=sign*(price-c)/atr
                    result.update(quote_state="observed",quote_aligned=delta>=0,
                                  quote_move_atr=round(delta,5),quote_timestamp=stamp.isoformat())
            except (ValueError,TypeError,KeyError,OverflowError):
                pass
        return result
    except (ValueError,TypeError,KeyError,OverflowError,AttributeError):
        return unavailable
