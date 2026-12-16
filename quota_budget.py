"""Conservative per-process credit estimate; provider snapshot is authoritative
only at the instant of retrieval. This is not a guarantee of account-wide usage.
"""
from datetime import datetime, timezone, timedelta
from math import ceil

class DailyBudget:
    def __init__(self, cap=750):
        self.cap=int(cap)
        if self.cap < 1:
            raise ValueError("Daily budget must be positive.")
        self.day=None
        self.used=0
        self.limit=self.cap

    def _roll(self, now=None):
        day=(now or datetime.now(timezone.utc)).astimezone(timezone.utc).date()
        changed=day!=self.day
        if changed:
            self.day=day
            self.used=0
            self.limit=self.cap
        return changed

    def sync(self, usage, now=None):
        self._roll(now)
        try:
            reported=int(usage["daily_usage"])
            limit=int(usage["plan_daily_limit"])
            if reported < 0 or limit <= 0:
                return
        except (KeyError, TypeError, ValueError, OverflowError):
            return
        self.used=max(self.used,reported+1)
        self.limit=min(self.cap,max(1,int(limit*0.95)))

    def reserve(self, cost=1, now=None):
        self._roll(now)
        if cost < 1 or self.used+cost>self.limit:
            return False
        self.used+=cost
        return True

    def snapshot(self, now=None):
        self._roll(now)
        return {"estimated_credits":self.used,"budget_limit":self.limit,"utc_day":self.day.isoformat()}


def adaptive_scan_interval(snapshot, pending_confirmation, now=None, base_interval=120, usage_interval=900):
    """Pace reads until UTC reset; accelerate only with projected credit headroom."""
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    base = max(120, int(base_interval))
    reset = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    seconds_left = (reset - now).total_seconds()
    remaining = max(0, int(snapshot['budget_limit']) - int(snapshot['estimated_credits']))
    # Account for usage polls and keep a buffer for candidate revalidation.
    available = remaining - ceil(seconds_left / max(900, int(usage_interval))) - 12
    if available <= 0:
        return base
    paced = ceil(seconds_left / available / 30) * 30
    normal = max(base, min(240, paced))
    # One early read plus one possible quote revalidation must fit the budget.
    if pending_confirmation and available >= ceil(seconds_left / normal) + 2:
        return 60
    return normal


def scan_budget_projection(snapshot, now=None, usage_interval=900, heartbeat_interval=240):
    """Read-only diagnostic: distinguish heartbeat cadence from provider read budget."""
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    reset = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    seconds = (reset-now).total_seconds()
    remaining = max(0, int(snapshot["budget_limit"])-int(snapshot["estimated_credits"]))
    available = max(0, remaining-ceil(seconds/max(900,int(usage_interval)))-12)
    required = ceil(seconds/max(120,int(heartbeat_interval)))
    return {"remaining":remaining,"available_scan_credits":available,
            "projected_scans":required,"headroom":available-required,
            "separate_read_pacing_needed":available<required,
            "minimum_read_interval":ceil(seconds/available) if available else None}
