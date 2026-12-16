"""Provider-only retrospective diagnostics. No live decision feedback."""
from collections import defaultdict
from learning_lab import prepare, nonoverlapping, stamp, MAX_ROWS

def review(rows, cutoff, boundary):
    if not isinstance(rows,list) or len(rows)>MAX_ROWS:
        raise ValueError("invalid batch")
    cutoff,boundary=stamp(cutoff),stamp(boundary)
    if boundary>=cutoff:
        raise ValueError("invalid split")
    items,audit=prepare(rows,cutoff)
    result=dict(audit=audit,horizons={},promotion_allowed=False,signals_enabled=False,broker_verified=False)
    for h in (1,5):
        data=nonoverlapping([r for r in items if r["expiry"]==h],h)
        train=[r for r in data if r["entry"]<boundary and r["available"]<boundary]
        test=[r for r in data if r["entry"]>=boundary]
        d=dict(train=len(train),test=len(test),state="HOLD",groups=[])
        result["horizons"][str(h)]=d
        if any(audit[k] for k in ("invalid_rows","conflicting_groups","opposed_windows")):
            continue
        if len(train)<100 or len(test)<50 or len({r["day"] for r in train})<5 or len({r["day"] for r in test})<2:
            continue
        def band(r):
            s=r["x"][-1]
            return 0 if s<80 else 1 if s<90 else 2 if s<95 else 3
        prior=(sum(r["y"] for r in train)+1)/(len(train)+2)
        counts=defaultdict(list)
        for r in train:
            counts[band(r)].append(r["y"])
        def predict(r):
            a=counts[band(r)]
            return (sum(a)+10*prior)/(len(a)+10)
        d.update(state="REVIEW_ONLY",brier=sum((predict(r)-r["y"])**2 for r in test)/len(test),
                 baseline_brier=sum((prior-r["y"])**2 for r in test)/len(test))
        for direction in ("CALL","PUT"):
            subset=[r for r in test if r["direction"]==direction]
            n=len(subset)
            d["groups"].append(dict(direction=direction,n=n,green=sum(r["y"] for r in subset),
                                    rate=sum(r["y"] for r in subset)/n if n else None,small_sample=n<30))
    return result
