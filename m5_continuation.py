"""Paired EURUSD M5 research. No network, orders, model or publication effects."""
import pandas as pd
from reliability import validate_ohlc

KEY = "m5_continuation_v1"
MIN = pd.Timedelta(minutes=1)


def context(row):
    if (row["provider"] != "twelvedata" or row["ativo"] != "FOREX:EURUSD"
            or row["expiration_minutes"] != 5 or row["direction"] not in ("CALL","PUT")):
        raise ValueError("scope")
    entry, target, observed, candle = (pd.Timestamp(row[k]) for k in
        ("entry_at","target_at","observed_at","candle_time"))
    if (any(t.tzinfo is None for t in (entry,target,observed,candle))
            or entry != observed.floor("min")+MIN or target != entry+5*MIN
            or candle != candle.floor("min") or candle+MIN > observed):
        raise ValueError("timing")
    return entry, target, observed, candle, (1 if row["direction"]=="CALL" else -1)


def window(frame, start, n):
    idx = pd.date_range(start, periods=n, freq="min")
    data = validate_ohlc(frame.loc[(frame.index>=idx[0]) & (frame.index<=idx[-1])])
    if len(data)!=n or not (data.index==idx).all():
        raise ValueError("incomplete")
    return data


def observe(row, frame):
    _, _, observed, candle, sign = context(row)
    lag = (observed-candle-MIN).total_seconds()
    if lag>120 or row["status"]!="PENDENTE":
        raise ValueError("stale")
    bars = window(frame,candle-15*MIN,16)
    prices = [float(v) for v in bars.close]
    steps = [sign*(b-a) for a,b in zip(prices,prices[1:])]
    blocks = [sum(steps[i:i+5]) for i in (0,5,10)]
    travel = sum(abs(v) for v in steps)
    efficiency = sum(steps)/travel if travel else 0.0
    # Two of three rolling blocks, including the latest, with follow-through.
    # Reject a single outsized bar carrying most of the directional progress.
    checks = dict(trend=sum(v>0 for v in blocks)>=2, recent=blocks[-1]>0,
                  persistence=sum(v>0 for v in steps[-5:])>=3,
                  follow_through=sum(steps[-2:])>0, efficiency=efficiency>=0.4,
                  distributed=max(steps)<=0.6*sum(max(v,0) for v in steps))
    return dict(state="observed", candidate=all(checks.values()), checks=checks,
                efficiency=round(efficiency,4), lag_seconds=round(lag,3),
                broker_verified=False, training_allowed=False)


RESUMPTION = "m5_resumption_v1"


def resumption(row, frame):
    """Shadow hypothesis on closed M1 bars only. Never substitute missing bars."""
    _, _, observed, candle, sign = context(row)
    lag = (observed-candle-MIN).total_seconds()
    if row["status"] != "PENDENTE" or lag > 120:
        raise ValueError("stale")
    bars = window(frame, candle-15*MIN, 16)
    # Integer micro-pips avoid asymmetric comparisons near equality.
    values = [sign*round(float(p)*10**10) for p in bars.close]
    moves = [b-a for a,b in zip(values,values[1:])]
    impulse = values[10]-values[0]
    dip = values[10]-min(values[11:14])
    checks = dict(early_trend=values[0] < values[5] < values[10],
                  distributed=sum(x>0 for x in moves[:10]) >= 6,
                  shallow_dip=values[13] < values[10] and 2*dip <= impulse,
                  two_steps=min(moves[-2:]) > 0,
                  recovered=values[15] >= values[10],
                  bounded_rebound=2*max(moves[-2:]) <= impulse)
    return dict(state="observed", candidate=all(checks.values()), checks=checks,
                lag_seconds=round(lag,3), stale=lag>=60,
                broker_verified=False, training_allowed=False)


def measure(row, frame, now):
    entry,target,_,_,sign = context(row)
    if pd.Timestamp(now)<target+MIN:
        raise ValueError("not settled")
    bars = window(frame,entry,6)
    values = [sign*float(p) for p in bars.open]
    diffs = [b-a for a,b in zip(values,values[1:])]
    # The target candle's high/low are after expiry and must never be counted.
    worst = min(sign*float(p) for p in (bars.low if sign==1 else bars.high).iloc[:5])
    return dict(state="observed", positive_minutes=sum(d>0 for d in diffs),
                strict_five=all(d>0 for d in diffs),
                ahead_each_minute=all(p>values[0] for p in values[1:]),
                adverse_pips=round(max(0.0,values[0]-worst)*10000,4),
                final_pips=round((values[-1]-values[0])*10000,4))


def annotate(row,frame,update=None,now=None):
    if row.get("expiration_minutes")!=5 or row.get("ativo")!="FOREX:EURUSD":
        return
    data=row.get("features") or {}
    if update is not None and (data.get(KEY) or {}).get("state")!="observed":
        return
    try:
        result=observe(row,frame) if update is None else measure(row,frame,now)
    except Exception:
        result={"state":"unavailable"}
    if update is None:
        if KEY in data or RESUMPTION in data:
            return  # Never revise a frozen decision with later observations.
        try:
            trial = resumption(row, frame)
        except Exception:
            trial = {"state":"unavailable"}
        row["features"]=dict(data,**{KEY:result,RESUMPTION:trial})
    else:
        update["features"]=dict(update.get("features",data),m5_path_v1=result)
