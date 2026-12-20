"""Local EUR/USD candle-age check. No worker, trades, alerts or database."""
import argparse
import json
import os
import time
from datetime import datetime, timedelta, timezone

import requests
from iq_digital_sessions import market_status
from market_guard import forex_market_status
from signal_quality_lab import observe_fetch_freshness
from twelvedata_feed import TwelveDataFeed


class SingleRead(requests.Session):
    def get(self, url, **kwargs):
        return super().get(url, allow_redirects=False, **kwargs)


def utcnow():
    return datetime.now(timezone.utc)


def available(now):
    return market_status(now)["open"] and forex_market_status(now)["open"]


def probe(live=False, clock=utcnow, sleep=time.sleep):
    now = clock()
    ready = bool(os.environ.get("TWELVE_DATA_API_KEY", "").strip())
    result = dict(mode="live" if live else "offline", key_present=ready,
                  calendar=market_status(now)["state"], requests_attempted=0,
                  broker_verified=False, local_only=True)
    if not live:
        return dict(result, state="offline_check")
    if not available(now):
        return dict(result, state="outside_session")
    if not ready:
        return dict(result, state="missing_key")
    target = now.replace(second=8, microsecond=0)
    if now > target:
        target += timedelta(minutes=1)
    if not available(target):
        return dict(result, state="outside_session")
    sleep((target-now).total_seconds())
    with SingleRead() as session:
        feed = TwelveDataFeed(session=session, timeout=10)
        start = clock()
        if not available(start) or not 0 <= (start-target).total_seconds() < 1:
            return dict(result, state="missed_phase")
        result.update(requests_attempted=1, started_utc=start.isoformat())
        try:
            frame = feed.get_candles(symbol="EUR/USD", interval="1min",
                                     outputsize=250, max_age_seconds=150)
            end = clock()
            diagnostic = observe_fetch_freshness(frame, start, end)
        except Exception as exc:
            return dict(result, state="read_failed", error_type=type(exc).__name__)
    if not available(end):
        return dict(result, state="session_ended")
    result.update(diagnostic)
    if result["state"] == "observed":
        result["same_boundary"] = (
            result["lag_at_fetch_start_seconds"] == result["lag_at_fetch_end_seconds"])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true",
                        help="One Twelve Data request at second 8 during a scheduled session")
    print(json.dumps(probe(parser.parse_args().live), sort_keys=True))
