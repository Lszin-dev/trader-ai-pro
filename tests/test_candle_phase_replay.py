"""Offline regression for the phase-8 hypothesis. No live credentials or quotes."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

from quote_timing import wait_for_candle_phase
from signal_quality_lab import observe_fetch_freshness
from twelvedata_feed import TwelveDataFeed


class CandlePhaseReplay(unittest.TestCase):
    def replay(self, second, published, phase, duration=0.4):
        minute = datetime(2026, 12, 18, 16, 58, tzinfo=timezone.utc)
        elapsed = 0.0

        def advance(seconds):
            nonlocal elapsed
            elapsed += seconds

        def clock():
            return minute + timedelta(seconds=second + elapsed)

        if phase:
            wait_for_candle_phase(8, clock=clock, monotonic=lambda: elapsed,
                                  sleep=advance)
        start = clock()
        # Simulate a provider snapshot fixed when the request starts.
        available = start >= minute + timedelta(seconds=published)
        rows = [
            dict(datetime=(minute - timedelta(minutes=i)).isoformat(),
                 open=1.1, high=1.101, low=1.099, close=1.1001)
            for i in range(36, 0 if available else 1, -1)
        ]
        feed = Mock(spec=TwelveDataFeed)
        feed._get.return_value = {"values": rows}
        end = start + timedelta(seconds=duration)
        frame = TwelveDataFeed.get_candles(feed, now=end, max_age_seconds=150)
        feed._get.assert_called_once()
        result = observe_fetch_freshness(frame, start, end)
        self.assertEqual(result["state"], "observed")
        self.assertFalse(result["broker_verified"])
        return (result["lag_at_fetch_start_seconds"],
                result["lag_at_fetch_end_seconds"], elapsed)

    def test_already_available(self):
        self.assertEqual(self.replay(3, 2, False), (0, 0, 0))
        self.assertEqual(self.replay(3, 2, True), (0, 0, 5))

    def test_release_between_reads(self):
        self.assertEqual(self.replay(3, 6, False), (60, 60, 0))
        self.assertEqual(self.replay(3, 6, True), (0, 0, 5))

    def test_release_after_eighth_second(self):
        self.assertEqual(self.replay(3, 9, False), (60, 60, 0))
        self.assertEqual(self.replay(3, 9, True), (60, 60, 5))

    def test_late_start_never_moves_to_next_minute(self):
        self.assertEqual(self.replay(9, 9, True), (0, 0, 0))

    def test_request_crosses_minute_plus_grace(self):
        self.assertEqual(self.replay(59, 3, True, duration=3.5), (0, 60, 0))


if __name__ == "__main__":
    unittest.main()
