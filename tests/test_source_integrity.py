import unittest
import pandas as pd
from source_integrity import compare_minute_samples

class SourceIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.t=pd.Timestamp("2026-12-03T15:52:00Z")
        self.frame=pd.DataFrame({"open":[1.08250,1.08258],"close":[1.08228,1.08245]},
            index=pd.DatetimeIndex([self.t-pd.Timedelta(minutes=1),self.t]))

    def test_exact_minute_comparison(self):
        result=compare_minute_samples([{"timestamp":self.t,"price":1.082275}],self.frame)
        self.assertEqual(result["pairs"],1)
        self.assertEqual(result["latest_ws_vs_open_pips"],3.05)
        self.assertEqual(result["latest_ws_vs_previous_close_pips"],0.05)
        self.assertFalse(result["broker_verified"])

    def test_no_nearest_or_future_substitution(self):
        samples=[{"timestamp":self.t+pd.Timedelta(seconds=1),"price":1.082275},
                 {"timestamp":self.t+pd.Timedelta(minutes=1),"price":1.082275}]
        self.assertEqual(compare_minute_samples(samples,self.frame)["pairs"],0)

    def test_duplicate_timestamp_is_one_pair(self):
        sample={"timestamp":self.t,"price":1.082275}
        self.assertEqual(compare_minute_samples([sample,sample],self.frame)["pairs"],1)

    def test_missing_previous_candle_is_not_substituted(self):
        self.assertEqual(compare_minute_samples([{"timestamp":self.t,"price":1.082275}],self.frame.iloc[-1:])["pairs"],0)
