"""Offline product health guard. No network, orders, or background tasks."""
from dataclasses import dataclass
import math
import time

from iq_mcp_feed import IQMarketDataError


@dataclass(frozen=True)
class HealthState:
    failures: int
    retry_at: float | None


class ProductHealthGuard:
    """One guard per product, serialized by the monitor lock.

    Three failed cycles trigger a 60-second cooldown by default.
    A recovery probe must validate an entire candle pair. Neutral cycles
    (e.g. closed markets) never count as failures or successful recovery.
    """
    def __init__(self, *, threshold=3, cooldown=60, clock=time.monotonic):
        if type(threshold) is not int or not 1 <= threshold <= 10:
            raise IQMarketDataError("Limite de falhas inválido.")
        if type(cooldown) is not int or not 1 <= cooldown <= 600:
            raise IQMarketDataError("Intervalo de recuperação inválido.")
        self.threshold = threshold
        self.cooldown = cooldown
        self._clock = clock
        self._last = None
        self._states = {}

    def _now(self):
        now = self._clock()
        if (type(now) not in (int, float) or not math.isfinite(now)
                or (self._last is not None and now < self._last)):
            raise IQMarketDataError("Relógio de proteção inconsistente.")
        self._last = now
        return now

    def state(self, product):
        if product not in ("digital", "forex"):
            raise IQMarketDataError("Produto inválido.")
        return self._states.get(product, HealthState(0, None))

    def allow(self, product):
        state = self.state(product)
        now = self._now()
        return state.retry_at is None or now >= state.retry_at

    def record(self, product, outcome):
        state = self.state(product)
        now = self._now()
        if outcome == "SUCCESS":
            self._states[product] = HealthState(0, None)
        elif outcome == "FAILURE":
            failures = min(state.failures + 1, self.threshold)
            retry_at = now + self.cooldown if failures >= self.threshold else None
            self._states[product] = HealthState(failures, retry_at)
        elif outcome == "NEUTRAL":
            if state.retry_at is not None:
                self._states[product] = HealthState(state.failures, now + self.cooldown)
        else:
            raise IQMarketDataError("Resultado de proteção inválido.")
