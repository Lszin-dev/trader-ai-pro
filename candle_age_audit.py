"""Bounded diagnostics of completed M1 bars. No quotes, decisions or API calls."""
from collections import deque
from datetime import timedelta, timezone

_recent = deque(maxlen=30)


def measure(opened, started, received, ready):
    times = (opened, started, received, ready)
    if any(t.utcoffset() is None for t in times):
        raise ValueError("timezone required")
    opened, started, received, ready = (t.astimezone(timezone.utc) for t in times)
    closed = opened + timedelta(minutes=1)
    if opened.second or opened.microsecond or not started <= received <= ready or closed > received:
        raise ValueError("inconsistent time bounds")
    def seconds(delta):
        return round(delta.total_seconds(), 3)
    return dict(request_utc=started.isoformat(), closed_utc=closed.isoformat(),
                age_at_request=seconds(started-closed),
                read_seconds=seconds(received-started),
                age_at_return=seconds(received-closed),
                full_minutes_at_return=(received-closed)//timedelta(minutes=1),
                post_read_seconds=seconds(ready-received),
                age_at_checkpoint=seconds(ready-closed))


def record(frame, started, received, ready, stage):
    try:
        point = measure(frame.index[-1].to_pydatetime(), started, received, ready)
        _recent.append(dict(point, stage=stage))
        return dict(state="observed", samples=list(_recent))
    except Exception:
        return dict(state="unavailable")
