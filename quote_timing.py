"""Bounded synchronization with provider quote arrival; never relax freshness."""
from datetime import datetime, timezone
import time

def wait_for_fresh_quote(stream, timeout=65, *, clock=None, monotonic=None, sleep=None, stop_requested=None, earliest_second=0):
    """Wait before requesting candles, not after confirming a stale setup.

    Require age <= 8 seconds at cycle start (entry validation still <= 15s)
    and at least 20 seconds until the next minute. No network calls here.
    """
    if type(earliest_second) is not int or not 0 <= earliest_second <= 8:
        raise ValueError("invalid earliest second")
    clock = clock or (lambda: datetime.now(timezone.utc))
    monotonic = monotonic or time.monotonic
    sleep = sleep or time.sleep
    stop_requested = stop_requested or (lambda: False)
    start = monotonic()
    deadline = start + max(0, min(float(timeout), 65))
    while True:
        if stop_requested():
            return {"state":"stopped","wait_seconds":round(monotonic()-start,3)}
        now = clock()
        quote = stream.current(now)
        lead = 60 - now.second - now.microsecond/1000000
        if quote and -2 <= quote["quote_age_seconds"] <= 8 and lead >= 20 and now.second >= earliest_second:
            return {"state":"aligned","wait_seconds":round(monotonic()-start,3),
                    "quote_timestamp":quote["quote_timestamp"],
                    "quote_age_seconds":quote["quote_age_seconds"]}
        state = stream.snapshot(now)["state"]
        if state not in ("receiving","subscribed","subscribing","connecting","starting"):
            return {"state":"stream_unavailable","wait_seconds":round(monotonic()-start,3)}
        remaining = deadline - monotonic()
        if remaining <= 0:
            return {"state":"timeout","wait_seconds":round(monotonic()-start,3)}
        sleep(min(0.25,remaining))
