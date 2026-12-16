import unittest
from unittest.mock import patch
import pandas as pd
from learning_calibration_review import review

class CalibrationReviewTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(review([], "2026-12-16T00:00Z","2026-12-10T00:00Z")["horizons"]["1"]["state"],"HOLD")
    def test_bad_split(self):
        with self.assertRaises(ValueError):
            review([], "2026-12-16T00:00Z","2026-12-17T00:00Z")
    def test_temporal_review(self):
        start=pd.Timestamp("2026-12-01T12:00Z")
        rows=[]
        for day in range(8):
            for i in range(30):
                t=start+pd.Timedelta(days=day,minutes=10*i)
                rows.append(dict(entry=t,available=t+pd.Timedelta(minutes=2),day=t.date(),expiry=1,
                                 x=[70 if i%2 else 98],y=i%2,direction="CALL" if i%2 else "PUT"))
        audit=dict(invalid_rows=0,conflicting_groups=0,opposed_windows=0)
        with patch("learning_calibration_review.prepare",return_value=(rows,audit)):
            r=review([], "2026-12-10T00:00Z","2026-12-07T00:00Z")
        d=r["horizons"]["1"]
        self.assertEqual(d["state"],"REVIEW_ONLY")
        self.assertLess(d["brier"],d["baseline_brier"])
        self.assertEqual(d["test"],60)
        self.assertFalse(r["signals_enabled"])
        self.assertEqual(r["horizons"]["5"]["state"],"HOLD")
