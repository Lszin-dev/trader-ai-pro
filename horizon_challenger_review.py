"""Offline chronological comparison, independent M1 and M5 PUT.

Fixed hypothesis family, one history-selected challenger per segment. Calibration
and selection never use the validation/holdout labels. No live decision feedback.
"""
from collections import defaultdict
from learning_lab import MAX_ROWS, TZ, prepare, nonoverlapping, stamp
from m5_recovery_review import _summary

VERSION = "horizon-challenger-v1"
MIN_HISTORY = 50
MIN_SELECTED = 25
MIN_VALIDATION = 30
MIN_HOLDOUT = 30


def _catalog(expiry, atr_median):
    # x: directional RSI, M1 ATR%, M5 ATR%, EMA gap/ATR, trend consistency,
    #    directional 3-minute momentum, uncalibrated technical score.
    if expiry == 1:
        return {
            "directional_momentum": lambda x: x[5] > 0,
            "moderate_directional_rsi": lambda x: 0 <= x[0] <= 20,
            "momentum_and_moderate_rsi": lambda x: x[5] > 0 and 0 <= x[0] <= 20,
            "atr_above_history_median": lambda x: x[1] >= atr_median,
            "momentum_and_atr": lambda x: x[5] > 0 and x[1] >= atr_median,
            "score_below_95": lambda x: x[-1] < 95,
            "score_90_or_higher": lambda x: x[-1] >= 90,
        }
    return {
        "score_below_95": lambda x: x[-1] < 95,
        "atr_above_history_median": lambda x: x[1] >= atr_median,
        "score_and_atr": lambda x: x[-1] < 95 and x[1] >= atr_median,
        "moderate_ema_extension": lambda x: x[3] < 1.0,
        "momentum_and_moderate_extension": lambda x: x[5] > 0 and x[3] < 1.0,
        "momentum_and_atr": lambda x: x[5] > 0 and x[1] >= atr_median,
    }


def _compare(items, predicate):
    accepted = [r for r in items if predicate(r["x"])]
    rejected = [r for r in items if not predicate(r["x"])]
    a, b, c = map(_summary, (items, accepted, rejected))
    return {"baseline":a,"selected":b,"rejected":c,
            "coverage":len(accepted)/len(items) if items else None,
            "delta":b["rate"]-a["rate"] if accepted else None}


def _median(values):
    from statistics import median
    return float(median(values)) if values else None


def study_segment(items, expiry, train_end, holdout_start):
    history = [r for r in items if r["entry"] < train_end and r["available"] < train_end]
    validation = [r for r in items if train_end <= r["entry"] < holdout_start
                  and r["available"] < holdout_start]
    holdout = [r for r in items if r["entry"] >= holdout_start]
    common = {"history":_summary(history),"validation":_summary(validation),
              "holdout":_summary(holdout),
              "purged":len(items)-len(history)-len(validation)-len(holdout),
              "selection":"history_only","chosen":None,"candidate_reports":{},
              "blockers":[]}
    days = {r["day"] for r in history}
    if len(history) < MIN_HISTORY or len(days) < 5:
        common["blockers"].append("INSUFFICIENT_HISTORY")
        return common
    median = _median([r["x"][1] for r in history])
    rules = _catalog(expiry, median)
    common["history_atr_median"] = median
    reports = {name:_compare(history, rule) for name, rule in rules.items()}
    common["candidate_reports"] = reports
    # All challengers are predeclared above. Require meaningful coverage and
    # improvement across at least 3 separate history dates before ranking.
    candidates = []
    for name, rule in rules.items():
        r = reports[name]
        day_items = defaultdict(list)
        for x in history:
            day_items[x["day"]].append(x)
        byday = [_compare(group, rule) for group in day_items.values()]
        positive_days = sum(d["selected"]["n"] >= 3 and d["delta"] is not None and d["delta"] > 0
                            for d in byday)
        r["positive_history_days"] = positive_days
        if (r["selected"]["n"] >= MIN_SELECTED and r["coverage"] >= .25
                and r["delta"] > 0 and positive_days >= 3):
            candidates.append((name, r["selected"]["wilson_lower_95"]))
    if not candidates:
        common["blockers"].append("NO_STABLE_HISTORY_CHALLENGER")
        return common
    chosen = max(candidates,key=lambda x:x[1])[0]  # ties preserve declared catalog order
    common["chosen"] = chosen
    rule = rules[chosen]
    common["history_comparison"] = reports[chosen]
    common["validation_comparison"] = _compare(validation,rule)
    common["holdout_comparison"] = _compare(holdout,rule)
    for name, segment, minimum in (("VALIDATION",validation,MIN_VALIDATION),
                                   ("HOLDOUT",holdout,MIN_HOLDOUT)):
        d = common[name.lower()+"_comparison"]
        if len(segment)<minimum or d["selected"]["n"]<MIN_SELECTED or len({r["day"] for r in segment})<2:
            common["blockers"].append("INSUFFICIENT_"+name)
        if d["delta"] is None or d["delta"] <= 0:
            common["blockers"].append("NO_"+name+"_IMPROVEMENT")
    return common


def review_horizons(rows, cutoff, train_end, holdout_start):
    if not isinstance(rows,list) or len(rows)>MAX_ROWS or any(not isinstance(r,dict) for r in rows):
        raise ValueError("invalid bounded batch")
    cutoff,train_end,holdout_start=map(stamp,(cutoff,train_end,holdout_start))
    if not train_end < holdout_start < cutoff:
        raise ValueError("invalid chronological split")
    if any(t.tz_convert(TZ)!=t.tz_convert(TZ).normalize() for t in (train_end,holdout_start)):
        raise ValueError("split requires BRT day boundary")
    result={"version":VERSION,"state":"HOLD","broker_verified":False,
            "signals_enabled":False,"promotion_allowed":False,"market_requests":0,
            "cutoff":cutoff.isoformat(),"train_end":train_end.isoformat(),
            "holdout_start":holdout_start.isoformat(),"ignored_expiry_rows":sum(r.get("expiration_minutes") not in (1,5) for r in rows),"segments":{}}
    for expiry, direction, key in ((1,None,"M1"),(5,"PUT","M5_PUT")):
        # Validate conflict groups BEFORE selecting PUT direction.
        data,audit=prepare([r for r in rows if r.get("expiration_minutes")==expiry],cutoff)
        data=nonoverlapping(data,expiry)
        if direction:
            data=[r for r in data if r["direction"]==direction]
        report=study_segment(data,expiry,train_end,holdout_start)
        report["audit"]=audit
        if any(audit[k] for k in ("invalid_rows","conflicting_groups","opposed_windows")):
            report["blockers"].append("INTEGRITY_REVIEW_REQUIRED")
        report["blockers"].append("INDEPENDENT_BROKER_VALIDATION_REQUIRED")
        result["segments"][key]=report
    return result

def main():
    import argparse
    import json
    from pathlib import Path
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input",required=True,type=Path)
    parser.add_argument("--cutoff",required=True)
    parser.add_argument("--train-end",required=True)
    parser.add_argument("--holdout-start",required=True)
    args=parser.parse_args()
    if args.input.stat().st_size>20_000_000:
        parser.error("input exceeds offline size limit")
    rows=json.loads(args.input.read_text(encoding="utf8"))
    print(json.dumps(review_horizons(rows,args.cutoff,args.train_end,args.holdout_start),
                     indent=2,allow_nan=False))

if __name__=="__main__":
    main()
