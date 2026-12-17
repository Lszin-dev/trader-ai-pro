"""Bounded synchronization with provider quote arrival; never relax freshness."""
from datetime import datetime, timezone
import time

def wait_for_fresh_quote(stream, timeout=65, *, clock=None, monotonic=None, sleep=None, stop_requested=None, earliest_second=0):
    """Wait before requesting candles, not after confirming a stale setup.

    Require age <= 8 seconds at cycle start (entry validation still <= 15s)
    and at least 20 seconds until the next minute. No network calls here.
    """
    if type(earliest_second) is not int or not 0 <= earliest_second <= 10:
        raise ValueError("invalid candle phase")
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

def wait_for_candle_phase(earliest_second=8, *, clock=None, monotonic=None, sleep=None, stop_requested=None):
    """Delay an already-planned candle read just past the minute boundary.

    Experimental timing only: no retry, additional request or relaxed data checks.
    At most ten seconds, interruptible. Does not wait for the next minute.
    """
    if type(earliest_second) is not int or not 0 <= earliest_second <= 10:
        raise ValueError("invalid candle phase")
    clock = clock or (lambda: datetime.now(timezone.utc))
    monotonic = monotonic or time.monotonic
    sleep = sleep or time.sleep
    stop_requested = stop_requested or (lambda:False)
    start = monotonic()
    now = clock()
    if now.tzinfo is None:
        raise ValueError("clock requires timezone")
    delay = max(0.,earliest_second-now.second-now.microsecond/1000000)
    deadline = start+delay
    while True:
        if stop_requested():
            return {"state":"stopped","wait_seconds":round(monotonic()-start,3)}
        time_left = deadline-monotonic()
        if time_left<=0:
            return {"state":"delayed" if delay else "already_in_phase",
                    "wait_seconds":round(monotonic()-start,3),
                    "earliest_second":earliest_second}
        sleep(min(.25,time_left))
