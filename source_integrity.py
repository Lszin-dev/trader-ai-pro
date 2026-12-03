"""Read-only same-provider timestamp audit. Never used for decisions or settlement."""
import math
from statistics import median
import pandas as pd

def compare_minute_samples(samples, frame, pip_size=0.0001):
    """Compare the minute-stamped WS price with REST open and previous close.

    Exact timestamps only, closed candles supplied by caller. No interpolation,
    nearest-neighbor matching, time-shifting, or inference of broker prices.
    """
    if not math.isfinite(pip_size) or pip_size <= 0:
        raise ValueError("Invalid pip size")
    pairs = {}
    for sample in samples:
        stamp = pd.Timestamp(sample["timestamp"])
        price = float(sample["price"])
        if stamp.tzinfo is None or stamp != stamp.floor("min") or not math.isfinite(price) or price <= 0:
            continue
        stamp = stamp.tz_convert("UTC")
        prev = stamp-pd.Timedelta(minutes=1)
        if stamp not in frame.index or prev not in frame.index:
            continue
        opening,closing = float(frame.at[stamp,"open"]),float(frame.at[prev,"close"])
        if not all(math.isfinite(v) and v>0 for v in (opening,closing)):
            continue
        pairs[stamp] = (abs(price-opening)/pip_size,abs(price-closing)/pip_size)
    if not pairs:
        return {"state":"no_exact_pairs","pairs":0,"broker_verified":False}
    stamps=sorted(pairs)[-30:]
    opens=[pairs[s][0] for s in stamps]
    closes=[pairs[s][1] for s in stamps]
    return {"state":"observed","pairs":len(stamps),"latest_timestamp":stamps[-1].isoformat(),
            "latest_ws_vs_open_pips":round(opens[-1],4),
            "latest_ws_vs_previous_close_pips":round(closes[-1],4),
            "median_ws_vs_open_pips":round(median(opens),4),
            "max_ws_vs_open_pips":round(max(opens),4),
            "median_ws_vs_previous_close_pips":round(median(closes),4),
            "max_ws_vs_previous_close_pips":round(max(closes),4),
            "broker_verified":False}
