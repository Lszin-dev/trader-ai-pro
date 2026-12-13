"""Read-only renewal diagnostics; never authorizes or extends a session."""
from datetime import datetime, timezone, timedelta
from iq_digital_sessions import stamp, load_schedule, load_forex_schedule

RENEWAL_WINDOW = timedelta(hours=48)

def describe(calendar, now):
    current=stamp(now)
    if calendar is None:
        return {"state":"invalid","valid_until":None,"last_window_end":None,
                "renewal_due":True,"broker_live_verified":False}
    begin,end,windows=calendar
    last=max((b for a,b in windows),default=None)
    if current>=end:
        state="expired"
    elif current<begin:
        state="not_yet_valid"
    elif last is None or current>=last:
        state="no_remaining_windows"
    elif min(last,end)-current<=RENEWAL_WINDOW:
        state="renewal_due"
    else:
        state="valid"
    return {"state":state,"valid_until":end.isoformat(),
            "last_window_end":last.isoformat() if last is not None else None,
            "renewal_due":state!="valid","broker_live_verified":False}

def calendar_health(now=None):
    current=stamp(now if now is not None else datetime.now(timezone.utc))
    return {"checked_at":current.isoformat(),
            "digital":describe(load_schedule(),current),
            "forex":describe(load_forex_schedule(),current)}
