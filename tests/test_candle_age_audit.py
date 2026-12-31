import json
import unittest
from datetime import datetime, timedelta
import pandas as pd
import candle_age_audit as audit


class Age(unittest.TestCase):
    def setUp(self):
        self.bar = datetime.fromisoformat("2026-12-30T16:15:00-03:00")
        self.call = self.bar + timedelta(seconds=125)
        self.end = self.call + timedelta(milliseconds=500)
        self.ready = self.end + timedelta(seconds=2)
        self.addCleanup(audit._recent.clear)

    def test_components(self):
        result = audit.measure(self.bar,self.call,self.end,self.ready)
        self.assertEqual(result["age_at_request"],65)
        self.assertEqual(result["read_seconds"],.5)
        self.assertEqual(result["age_at_return"],65.5)
        self.assertEqual(result["full_minutes_at_return"],1)
        self.assertEqual(result["post_read_seconds"],2)
        self.assertEqual(result["age_at_checkpoint"],67.5)

    def test_rollover(self):
        result = audit.measure(self.bar,self.bar+timedelta(seconds=59),self.bar+timedelta(seconds=60),self.ready)
        self.assertEqual(result["age_at_request"],-1)
        self.assertEqual(result["age_at_return"],0)

    def test_invalid(self):
        for t in (self.bar.replace(tzinfo=None),self.bar.replace(second=1),self.bar+timedelta(minutes=2)):
            with self.assertRaises(ValueError):
                audit.measure(t,self.call,self.end,self.ready)
        self.assertEqual(audit.record(None,None,None,None,"test"),{"state":"unavailable"})

    def test_window(self):
        frame = pd.DataFrame(index=pd.DatetimeIndex([self.bar]))
        for _ in range(35):
            r = audit.record(frame,self.call,self.end,self.ready,"digital_paused")
        self.assertEqual(len(r["samples"]),30)
        json.dumps(r,allow_nan=False)
