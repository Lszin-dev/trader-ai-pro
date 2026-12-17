"""M5-only offline challenger review. No network, orders or publication.

A fixed candidate must be specified before its prospective assessment. Historical
results are provider proxies, not broker settlement or calibrated probabilities.
"""
from math import isfinite, sqrt
from collections import defaultdict
from learning_lab import MAX_ROWS, prepare, nonoverlapping, stamp, TZ

VERSION = "m5-recovery-review-v1"


def _summary(items):
    n = len(items)
    g = sum(r["y"] for r in items)
    rate = g / n if n else None
    lower = None
    if n:
        z = 1.96
        lower = ((rate + z*z/(2*n) - z*sqrt(rate*(1-rate)/n + z*z/(4*n*n)))
                 / (1 + z*z/n))
    return {"n": n, "green": g, "red": n-g, "rate": rate,
            "wilson_lower_95": max(0., lower) if lower is not None else None}


def _compare(items, score_ceiling, atr_floor):
    # No direction flipping. Selection uses pre-entry features only.
    accepted, rejected = [], []
    for r in items:
        (accepted if r["x"][-1] < score_ceiling and r["x"][1] >= atr_floor
         else rejected).append(r)
    base, picked, skipped = map(_summary, (items, accepted, rejected))
    return {"baseline": base, "candidate": picked, "rejected": skipped,
            "coverage": len(accepted)/len(items) if items else None,
            "delta": picked["rate"]-base["rate"] if accepted else None}


def review_m5(rows, cutoff, holdout_start, *, score_ceiling, atr_floor):
    if not isinstance(rows, list) or len(rows) > MAX_ROWS or any(not isinstance(r, dict) for r in rows):
        raise ValueError("invalid bounded batch")
    if any(isinstance(x, bool) for x in (score_ceiling, atr_floor)):
        raise ValueError("invalid candidate thresholds")
    score_ceiling, atr_floor = float(score_ceiling), float(atr_floor)
    if not (isfinite(score_ceiling) and 0 < score_ceiling <= 101
            and isfinite(atr_floor) and atr_floor >= 0):
        raise ValueError("invalid candidate thresholds")
    cutoff, boundary = stamp(cutoff), stamp(holdout_start)
    if boundary >= cutoff or boundary.tz_convert(TZ) != boundary.tz_convert(TZ).normalize():
        raise ValueError("holdout must start at a complete BRT day before cutoff")
    # M1 is never used for the M5 review. Unknown expiry is audited, not silently discarded.
    scope = [r for r in rows if r.get("expiration_minutes") != 1]
    data, audit = prepare(scope, cutoff)
    data = [r for r in data if r["expiry"] == 5]
    items = nonoverlapping(data, 5)
    train = [r for r in items if r["entry"] < boundary and r["available"] < boundary]
    holdout = [r for r in items if r["entry"] >= boundary]
    by_day = defaultdict(list)
    for r in holdout:
        by_day[str(r["day"])].append(r)
    historical = _compare(train, score_ceiling, atr_floor)
    test = _compare(holdout, score_ceiling, atr_floor)
    blockers = []
    if any(audit[k] for k in ("invalid_rows", "conflicting_groups", "opposed_windows")):
        blockers.append("INTEGRITY_REVIEW_REQUIRED")
    if len(train) < 100 or len({r["day"] for r in train}) < 5:
        blockers.append("INSUFFICIENT_HISTORY")
    if len(holdout) < 50 or len(by_day) < 2:
        blockers.append("INSUFFICIENT_HOLDOUT")
    if test["candidate"]["n"] < 30:
        blockers.append("INSUFFICIENT_SELECTED_SAMPLE")
    if test["delta"] is None or test["delta"] <= 0:
        blockers.append("NO_HOLDOUT_IMPROVEMENT")
    # Even a favorable provider-only holdout cannot authorize live use.
    blockers.append("INDEPENDENT_BROKER_VALIDATION_REQUIRED")
    return {"version": VERSION, "state": "HOLD", "expiry_minutes": 5,
            "scope": "provider_only_offline", "broker_verified": False,
            "signals_enabled": False, "promotion_allowed": False, "market_requests": 0,
            "cutoff": cutoff.isoformat(), "holdout_start": boundary.isoformat(),
            "candidate_rule": {"score_ceiling_exclusive": score_ceiling, "atr_pct_1m_floor_inclusive": atr_floor},
            "audit": {**audit, "m1_excluded": len(rows)-len(scope),
                      "overlap_excluded": len(data)-len(items),
                      "boundary_purged": len(items)-len(train)-len(holdout)},
            "history": historical, "holdout": test,
            "holdout_by_day": {day: _compare(group, score_ceiling, atr_floor)
                               for day, group in sorted(by_day.items())},
            "holdout_by_direction": {direction: _compare([r for r in holdout if r["direction"]==direction],
                                                       score_ceiling, atr_floor)
                                     for direction in ("CALL", "PUT")},
            "blockers": blockers,
            "interval_note": "Descriptive Wilson lower bound; residual market dependence may widen uncertainty."}


def main():
    """Read an already-exported JSON array; no DB connection or API credentials."""
    import argparse
    import json
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--cutoff", required=True)
    parser.add_argument("--holdout-start", required=True)
    parser.add_argument("--score-ceiling", required=True, type=float)
    parser.add_argument("--atr-floor", required=True, type=float)
    args = parser.parse_args()
    if args.input.stat().st_size > 20_000_000:
        parser.error("input exceeds offline size limit")
    rows = json.loads(args.input.read_text(encoding="utf-8"))
    print(json.dumps(review_m5(rows, args.cutoff, args.holdout_start,
                               score_ceiling=args.score_ceiling, atr_floor=args.atr_floor),
                     indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
