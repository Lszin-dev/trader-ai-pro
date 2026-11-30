"""Parallel prospective experiments; not broker signals."""
from experimental_profiles import select_profile
from reliability import advance_confirmation, should_revalidate, quote_is_current
from research import create_trials, record_trials
from datetime import datetime, timezone
import pandas as pd

VERSIONS = {"equilibrado": "experimental-balanced-v1", "exploratorio": "experimental-exploratory-v1"}

def observe_profiles(states, asset, diagnostics, candle, max_gap, minimum):
    result = {}
    for profile in VERSIONS:
        key = (asset, profile)
        selected = select_profile({"direction_diagnostics": diagnostics}, profile)
        state, advanced = advance_confirmation(states.get(key), selected["signal"], candle, max_gap)
        if state is None:
            states.pop(key, None)
        else:
            states[key] = state
        result[profile] = {"candidate": selected["signal"], "score": selected["score"],
                           "confirmations": state["count"] if state else 0,
                           "ready": should_revalidate(state, advanced, minimum)}
    return result

def register_profiles(states, asset, observations, diagnostics, candle, quote, now=None, recorder=record_trials):
    current = datetime.now(timezone.utc) if now is None else now
    if not quote_is_current(quote, current, max_age_seconds=15):
        return []
    if not 0 <= (pd.Timestamp(current) - (pd.Timestamp(candle)+pd.Timedelta(minutes=1))).total_seconds() <= 150:
        return []
    rows, profiles = [], []
    for profile, item in observations.items():
        if not item["ready"]:
            continue
        direction = item["candidate"]
        rows += create_trials("twelvedata", asset, candle, current, direction, item["score"],
                              {"experimental": True, "profile": profile, "confirmations": item["confirmations"],
                               "checks": diagnostics[direction]["checks"], "metrics": diagnostics[direction]["metrics"]},
                              strategy_version=VERSIONS[profile])
        profiles.append(profile)
    if not rows:
        return []
    inserted = recorder(rows).data or []
    events = []
    for profile in profiles:
        matched = [row for row in inserted if row.get("strategy_version")==VERSIONS[profile]]
        if len(matched)==2:
            states[(asset,profile)]["revalidated"]=True
            events.append({"profile":profile,"direction":observations[profile]["candidate"],
                           "event_at":pd.Timestamp(current).isoformat(),"entry_at":matched[0]["entry_at"]})
    return events
