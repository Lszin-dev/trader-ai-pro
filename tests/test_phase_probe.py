import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch, Mock
import pandas as pd
import phase_probe as p


class PhaseProbeTests(unittest.TestCase):
    def setUp(self):
        self.time = datetime(2026, 12, 21, 13, 0, 3, tzinfo=timezone.utc)
        self.enter_patch(patch.dict(p.os.environ, {"TWELVE_DATA_API_KEY": "test-only"}))
        self.enter_patch(patch.object(p, "market_status", return_value={"state": "scheduled_open", "open": True}))
        self.read = self.enter_patch(patch.object(p.TwelveDataFeed, "get_candles"))
        self.read.return_value = pd.DataFrame(index=pd.DatetimeIndex([self.time - timedelta(seconds=63)]))

    def enter_patch(self, item):
        self.addCleanup(item.stop)
        return item.start()

    def advance(self, seconds):
        self.time += timedelta(seconds=seconds)

    def run_probe(self, live=True):
        return p.probe(live, lambda: self.time, self.advance)

    def test_default_is_local(self):
        self.assertEqual(p.probe()["requests_attempted"], 0)
        self.read.assert_not_called()

    def test_closed(self):
        p.market_status.return_value["open"] = False
        self.assertEqual(self.run_probe()["state"], "outside_session")
        self.read.assert_not_called()

    def test_missing_key(self):
        with patch.dict(p.os.environ, {"TWELVE_DATA_API_KEY": ""}):
            self.assertEqual(self.run_probe()["state"], "missing_key")
        self.read.assert_not_called()

    def test_one_read(self):
        result = self.run_probe()
        self.assertEqual(self.time.second, 8)
        self.assertEqual(result["lag_at_fetch_end_seconds"], 0)
        self.assertEqual(result["age_at_fetch_end_seconds"], 8)
        self.read.assert_called_once()

    def test_next_minute(self):
        self.advance(6)
        result = self.run_probe()
        self.assertEqual((self.time.minute, self.time.second), (1, 8))
        self.assertEqual(result["lag_at_fetch_end_seconds"], 60)
        self.read.assert_called_once()

    def test_no_retry_or_secret(self):
        self.read.side_effect = RuntimeError("test-only")
        report = self.run_probe()
        self.assertEqual(report["state"], "read_failed")
        self.assertNotIn("test-only", str(report))
        self.read.assert_called_once()

    def test_missed_phase(self):
        result = p.probe(True, lambda: self.time, lambda s: self.advance(s+2))
        self.assertEqual(result["state"], "missed_phase")
        self.read.assert_not_called()
