"""Measurement only: provider outcome sensitivity and prospective comparisons."""
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
import math

def _price(value):
    try:
        p = Decimal(str(value))
        if p.is_finite() and p > 0:
            return p
    except (InvalidOperation, ValueError, TypeError):
        pass
    return None

def signed_pips(asset, direction, entry, final):
    if asset != "FOREX:EURUSD" or direction not in ("CALL", "PUT"):
        return None
    a, b = _price(entry), _price(final)
    if a is None or b is None:
        return None
    return (b-a)*10000*(1 if direction=="CALL" else -1)

def extension_hypothesis(metrics):
    """Exploratory threshold selected after historical review; freeze prospectively."""
    try:
        gap = float(metrics["ema_gap_5m_atr"])
        if math.isfinite(gap) and gap >= 0:
            return {"state":"observed","ema_gap_5m_atr":gap,"eligible":gap<=1.0,
                    "threshold":1.0}
    except (TypeError, ValueError, KeyError, OverflowError):
        pass
    return {"state":"unavailable","eligible":None,"threshold":1.0}

def _stamp(value):
    stamp = datetime.fromisoformat(value.replace("Z","+00:00")) if isinstance(value,str) else value
    if stamp.tzinfo is None:
        raise ValueError("Timezone required")
    return stamp

def ws_comparison(row, update, samples, current):
    """Exact minute-stamped provider snapshots, not trade execution or broker ticks."""
    unknown = {"state":"unavailable","broker_verified":False}
    if row.get("ativo")!="FOREX:EURUSD" or row.get("provider")!="twelvedata":
        return unknown
    try:
        now, entry, target = map(_stamp,(current,row["entry_at"],row["target_at"]))
        if target<=entry or now<target or row["direction"] not in ("CALL","PUT"):
            return unknown
        wanted={entry:set(),target:set()}
        for sample in samples:
            try:
                stamp=_stamp(sample["timestamp"])
                lag=float(sample["receive_lag_seconds"])
                p=_price(sample["price"])
                if stamp in wanted and p is not None and 0<=lag<=15 and stamp+timedelta(seconds=lag)<=now:
                    wanted[stamp].add(p)
            except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
                continue
        if any(len(v)!=1 for v in wanted.values()):
            return dict(unknown,entry_available=len(wanted[entry])==1,target_available=len(wanted[target])==1)
        a,b=next(iter(wanted[entry])),next(iter(wanted[target]))
        move=signed_pips(row["ativo"],row["direction"],a,b)
        ws="ACERTO" if move>0 else "ERRO" if move<0 else "EMPATE"
        rest=update.get("status")
        return {"state":"observed","broker_verified":False,"ws_entry":str(a),"ws_final":str(b),
                "ws_status":ws,"ws_signed_pips":str(move),"rest_status":rest,
                "agree":ws==rest if rest in ("ACERTO","ERRO","EMPATE") else None}
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return unknown
