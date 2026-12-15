"""V27 research: offline, retrospective, no live predictions or decision feedback."""
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
import logging
import math
import numpy as np
import pandas as pd

VERSION="learning-logistic-v3-study"
TZ=ZoneInfo("America/Sao_Paulo")
PROFILES=("technical-v2.1","experimental-balanced-v1","experimental-exploratory-v1")
MIN_TRAIN=100
MIN_TEST=50
MIN_TRAIN_PER_CLASS=10
MIN_TEST_PER_CLASS=5
MAX_ROWS=5000
FEATURES=("rsi_directional","atr_pct_1m","atr_pct_5m","ema_gap_5m_atr","trend_consistency_5m","momentum_directional","technical_score")
REPORT={"version":VERSION,"state":"pending","broker_verified":False}
_ATTEMPT_DAY=None
logger=logging.getLogger(__name__)

def stamp(x):
    t=pd.Timestamp(x)
    if pd.isna(t) or t.tzinfo is None:
        raise ValueError("timestamp requires timezone")
    return t.tz_convert("UTC")

def features(row):
    m=row["features"]["metrics"]
    sign=1 if row["direction"]=="CALL" else -1
    v=[sign*(float(m["rsi_1m"])-50),float(m["atr_pct_1m"]),
       float(m["atr_pct_5m"]),float(m["ema_gap_5m_atr"]),
       float(m["trend_consistency_5m"]),sign*float(m["momentum_3m"]),float(row["score"])]
    if not all(math.isfinite(x) for x in v):
        raise ValueError("invalid features")
    if not -50<=v[0]<=50 or min(v[1:4])<0 or not 0<=v[4]<=100 or not 0<=v[6]<=100:
        raise ValueError("invalid feature ranges")
    return v

def prepare(rows,cutoff):
    """Deduplicate before fitting; exclude conflicts and unavailable labels."""
    cutoff=stamp(cutoff)
    grouped=defaultdict(list)
    invalid=0
    for r in rows:
        try:
            if r["provider"]!="twelvedata" or r["ativo"]!="FOREX:EURUSD" or r["strategy_version"] not in PROFILES:
                continue
            if r["direction"] not in ("CALL","PUT") or r["expiration_minutes"] not in (1,5):
                raise ValueError("invalid direction/expiry")
            entry=stamp(r["entry_at"]); target=stamp(r["target_at"])
            observed=stamp(r["observed_at"]); registered=stamp(r["registered_at"])
            candle=stamp(r["candle_time"])
            if not candle+pd.Timedelta(minutes=1)<=observed<=registered<entry or target!=entry+pd.Timedelta(minutes=r["expiration_minutes"]):
                raise ValueError("invalid event timing")
            if entry>=cutoff:
                continue
            grouped[(entry,r["expiration_minutes"],r["direction"])].append(r)
        except (KeyError,ValueError,TypeError,OverflowError):
            invalid+=1
    # Do not treat opposite directions at one entry/horizon as independent examples.
    directions=defaultdict(set)
    for entry,expiry,direction in grouped:
        directions[(entry,expiry)].add(direction)
    opposed={key for key,values in directions.items() if len(values)>1}
    data=[]
    excluded=conflicting=0
    for (entry,expiry,direction),group in grouped.items():
        if (entry,expiry) in opposed:
            excluded+=1
            continue
        try:
            outcomes={r["status"] for r in group}
            if len(outcomes)!=1 or not outcomes <= {"ACERTO","ERRO"}:
                conflicting+=int(len(outcomes)>1)
                excluded+=1
                continue
            available=max(stamp(r["evaluated_at"]) for r in group)
            target=entry+pd.Timedelta(minutes=expiry)
            if not target+pd.Timedelta(minutes=1)<=available<cutoff or any(not target+pd.Timedelta(minutes=1)<=stamp(r["evaluated_at"])<cutoff for r in group):
                excluded+=1
                continue
            if len({(float(r["entry_price"]),float(r["final_price"])) for r in group})!=1:
                conflicting+=1
                excluded+=1
                continue
            # Select earliest recorded profile; tie break deterministically.
            r=min(group,key=lambda x:(stamp(x["registered_at"]),stamp(x["observed_at"]),PROFILES.index(x["strategy_version"]),stamp(x["candle_time"])))
            price_a,price_b=float(r["entry_price"]),float(r["final_price"])
            if not all(math.isfinite(p) and p>0 for p in (price_a,price_b)):
                raise ValueError("invalid price")
            move=(price_b-price_a)*(1 if direction=="CALL" else -1)
            outcome=next(iter(outcomes))
            if move==0 or (move>0)!=(outcome=="ACERTO"):
                raise ValueError("inconsistent label")
            data.append({"entry":entry,"available":available,"day":entry.tz_convert(TZ).date(),"expiry":expiry,
                         "x":features(r),"y":int(outcome=="ACERTO"),"direction":direction})
        except (KeyError,TypeError,ValueError,OverflowError):
            excluded+=1
    return sorted(data,key=lambda r:r["entry"]),{"raw_rows":len(rows),"unique_groups":len(grouped),"invalid_rows":invalid,"excluded_groups":excluded,"opposed_windows":len(opposed),"conflicting_groups":conflicting,"usable":len(data)}

def sigmoid(z):
    return 1/(1+np.exp(-np.clip(z,-35,35)))

def fit(train,test):
    x=np.array([r["x"] for r in train],dtype=float)
    y=np.array([r["y"] for r in train],dtype=float)
    xt=np.array([r["x"] for r in test],dtype=float)
    yt=np.array([r["y"] for r in test],dtype=float)
    mean=x.mean(axis=0)
    scale=x.std(axis=0)
    scale=np.where(scale>1e-12,scale,1.0)
    x=np.clip((x-mean)/scale,-10,10); xt=np.clip((xt-mean)/scale,-10,10)
    w=np.zeros(x.shape[1]); b=0.0
    # Fixed hyperparameters; no tuning on the test set.
    for _ in range(300):
        err=sigmoid(x@w+b)-y
        w-=0.05*((x.T@err)/len(y)+0.1*w)
        b-=0.05*float(err.mean())
    pred=sigmoid(xt@w+b)
    prior=float(y.mean())
    # Retrospective score only. This is not a broker win probability.
    chosen=pred>=0.5
    n=int(chosen.sum())
    return {"model_accuracy":round(float(((pred>=0.5)==yt).mean()),4),
            "baseline_accuracy":round(float(((prior>=0.5)==yt).mean()),4),
            "model_brier":round(float(((pred-yt)**2).mean()),6),
            "baseline_brier":round(float(((prior-yt)**2).mean()),6),
            "test_green_rate":round(float(yt.mean()),4),
            "selected_n":n,"selected_green_rate":round(float(yt[chosen].mean()),4) if n else None}

def nonoverlapping(items, expiry):
    """Fixed chronological thinning, no outcome-dependent selection."""
    kept=[]
    end=None
    for r in items:
        if end is not None and r["entry"]<end:
            continue
        kept.append(r)
        end=r["entry"]+pd.Timedelta(minutes=expiry)
    return kept


def describe_study(items):
    """Descriptive, not a strategy selection rule or calibrated confidence."""
    groups=defaultdict(lambda:{"green":0,"red":0})
    for r in items:
        hour=r["entry"].tz_convert(TZ).hour
        score=r["x"][-1]
        band="95-100" if score>=95 else "90-<95" if score>=90 else "80-<90" if score>=80 else "<80"
        trend=r["x"][4]
        trend_band="100" if trend>=100 else "66-<100" if trend>=66 else "<66"
        for key in (("direction",r["direction"]),("hour_brt",str(hour)),("score",band),("trend_proxy",trend_band)):
            groups[key]["green" if r["y"] else "red"]+=1
    return [{"dimension":k[0],"group":k[1],**v} for k,v in sorted(groups.items())]


def build_report(rows,cutoff):
    if not isinstance(rows,list) or len(rows)>MAX_ROWS:
        raise ValueError("invalid bounded study batch")
    data,audit=prepare(rows,cutoff)
    result={"version":VERSION,"state":"observed","cutoff":stamp(cutoff).isoformat(),
            "broker_verified":False,"scope":"Retrospective provider-only research; no promotion",
            "promotion_allowed":False,"live_predictions_enabled":False,"market_requests":0,
            "minimum_train":MIN_TRAIN,"minimum_test":MIN_TEST,"minimum_train_per_class":MIN_TRAIN_PER_CLASS,
            "minimum_test_per_class":MIN_TEST_PER_CLASS,"audit":audit,"horizons":{}}
    for expiry in (1,5):
        all_items=[r for r in data if r["expiry"]==expiry]
        items=nonoverlapping(all_items,expiry)
        days=sorted({r["day"] for r in items})
        d={"state":"insufficient_sample","usable":len(items),"days":len(days),
           "greens":sum(r["y"] for r in items),"train_n":0,"test_n":0,
           "train_days":0,"test_days":0,"blockers":[],
           "overlap_excluded":len(all_items)-len(items),"study":describe_study(items)}
        result["horizons"][str(expiry)]=d
        if audit["invalid_rows"] or audit["conflicting_groups"] or audit["opposed_windows"]:
            d["blockers"]=["INTEGRITY_REVIEW_REQUIRED"]
            continue
        if len(days)<2:
            d["blockers"]=["INSUFFICIENT_DAYS","INSUFFICIENT_TRAIN_ROWS","INSUFFICIENT_TEST_ROWS"]
            continue
        # Whole BRT days, chronological 80/20, at least two test days.
        split=max(1,min(int(len(days)*0.8),len(days)-2))
        boundary=days[split]
        boundary_time=pd.Timestamp(boundary,tz=TZ).tz_convert("UTC")
        train=[r for r in items if r["day"]<boundary and r["available"]<boundary_time]
        test=[r for r in items if r["day"]>=boundary]
        train_days=len({r["day"] for r in train})
        test_days=len({r["day"] for r in test})
        train_classes=min(sum(r["y"] for r in train),sum(1-r["y"] for r in train))
        test_classes=min(sum(r["y"] for r in test),sum(1-r["y"] for r in test))
        d.update(train_n=len(train),test_n=len(test),test_start=str(boundary),
                 train_days=train_days,test_days=test_days,
                 train_minority_n=train_classes,test_minority_n=test_classes,
                 purged=len(items)-len(train)-len(test))
        checks=((train_days>=5,"INSUFFICIENT_TRAIN_DAYS"),
                (test_days>=2,"INSUFFICIENT_TEST_DAYS"),
                (len(train)>=MIN_TRAIN,"INSUFFICIENT_TRAIN_ROWS"),
                (len(test)>=MIN_TEST,"INSUFFICIENT_TEST_ROWS"),
                (train_classes>=MIN_TRAIN_PER_CLASS,"INSUFFICIENT_TRAIN_CLASSES"),
                (test_classes>=MIN_TEST_PER_CLASS,"INSUFFICIENT_TEST_CLASSES"))
        d["blockers"]=[reason for passed,reason in checks if not passed]
        if d["blockers"]:
            continue
        d.update(fit(train,test),state="retrospective_only")
    return result

def fetch_rows(db,cutoff):
    """Bounded pagination; cutoff freezes completed history, not a transaction snapshot."""
    cutoff=stamp(cutoff)
    begin=cutoff-pd.Timedelta(days=90)
    rows=[]; expected=None
    for offset in range(0,MAX_ROWS+1,500):
        response=(db.table("pesquisa_sinais").select(
            "provider,ativo,strategy_version,candle_time,observed_at,registered_at,direction,expiration_minutes,entry_at,target_at,score,features,status,entry_price,final_price,evaluated_at",count="exact")
            .eq("provider","twelvedata").eq("ativo","FOREX:EURUSD").in_("strategy_version",list(PROFILES))
            .gte("entry_at",begin.isoformat()).lt("entry_at",cutoff.isoformat())
            .order("entry_at").order("strategy_version").order("candle_time").order("expiration_minutes")
            .range(offset,offset+499).execute())
        if response.count is None or response.count>MAX_ROWS:
            raise RuntimeError("row limit or unavailable exact count")
        if expected is None:
            expected=response.count
        if expected!=response.count:
            raise RuntimeError("row count changed")
        page=response.data or []
        rows.extend(page)
        if len(rows)==expected:
            keys={(r["provider"],r["ativo"],r["strategy_version"],r["candle_time"],r["expiration_minutes"]) for r in rows}
            if len(keys)!=len(rows):
                raise RuntimeError("duplicate rows")
            return rows
        if not page or len(rows)>expected:
            raise RuntimeError("incomplete pages")
    raise RuntimeError("row limit reached")

def study_cutoff(now, calendar=None):
    """One daytime Digital close per BRT day, with a fixed settlement grace.

    Unknown schedules or short gaps are not eligible. This is a scheduled
    closure, not a claim of broker availability. No market requests.
    """
    from iq_digital_sessions import load_schedule, market_status, next_midnight
    current=stamp(now)
    cal=load_schedule() if calendar is None else calendar
    if not cal or market_status(current.to_pydatetime(),cal)["state"]!="scheduled_closed":
        return None
    day=current.tz_convert(TZ).date()
    ended=[min(pd.Timestamp(b),pd.Timestamp(next_midnight(a))) for a,b in cal[2]
           if pd.Timestamp(a).tz_convert(TZ).date()==day and
           min(pd.Timestamp(b),pd.Timestamp(next_midnight(a)))<=current]
    if not ended:
        return None
    close=max(ended)
    cutoff=close+pd.Timedelta(minutes=10)
    future=[pd.Timestamp(a) for a,b in cal[2] if pd.Timestamp(a)>current]
    next_open=min(future) if future else pd.Timestamp(cal[1])
    if current<cutoff or next_open-current<pd.Timedelta(minutes=15):
        return None
    return cutoff


def refresh_if_due(now=None,client=None,*,after_digital_close=True):
    """At most one attempt per BRT day/process in a dated Digital closure."""

    global _ATTEMPT_DAY,REPORT
    current=stamp(datetime.now(timezone.utc) if now is None else now)
    day=current.tz_convert(TZ).date()
    if after_digital_close:
        cutoff=study_cutoff(current)
        if cutoff is None:
            return REPORT
    else:
        from iq_digital_sessions import market_status, forex_session_status
        if any(s['state']!='scheduled_closed' for s in (market_status(current.to_pydatetime()),forex_session_status(current.to_pydatetime()))):
            return REPORT
        cutoff=pd.Timestamp(day,tz=TZ).tz_convert('UTC')
    if _ATTEMPT_DAY==day:
        return REPORT
    _ATTEMPT_DAY=day
    try:
        if client is None:
            from historico import obter_cliente
            client=obter_cliente()
        REPORT=build_report(fetch_rows(client,cutoff),cutoff)
        logger.info("Learning research: %s",REPORT["state"])
    except Exception:
        REPORT={"version":VERSION,"state":"unavailable","broker_verified":False,"cutoff":str(day)}
        logger.warning("Learning research unavailable; official strategy unchanged.")
    return REPORT
