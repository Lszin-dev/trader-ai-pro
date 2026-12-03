import unittest
import pandas as pd
from reversal_lab import reversal_features

class ReversalLabTests(unittest.TestCase):
    def frame(self,sign=1):
        close=[1.1+sign*i*0.0001 for i in range(40)]
        return pd.DataFrame({"open":[c-sign*0.00007 for c in close],"close":close,
                             "high":[c+0.00010 for c in close],"low":[c-0.00010 for c in close]},
            index=pd.date_range("2026-12-03T12:00:00Z",periods=40,freq="min"))

    def test_symmetric_direction(self):
        up,down=self.frame(),self.frame(-1)
        current=up.index[-1]+pd.Timedelta(minutes=1,seconds=5)
        a=reversal_features(up,"CALL",current)
        b=reversal_features(down,"PUT",current)
        self.assertEqual(a["state"],"observed")
        self.assertEqual(a["checks"],b["checks"])
        self.assertAlmostEqual(a["extension_ema9_atr"],b["extension_ema9_atr"])

    def test_adverse_quote_is_diagnostic_not_result(self):
        frame=self.frame(-1)
        current=frame.index[-1]+pd.Timedelta(minutes=1,seconds=5)
        quote={"valid":True,"provider":"twelvedata","price":float(frame.close.iloc[-1])+0.0002,
               "quote_timestamp":(current-pd.Timedelta(seconds=2)).isoformat()}
        a=reversal_features(frame,"PUT",current,quote)
        self.assertEqual(a["quote_state"],"observed")
        self.assertFalse(a["quote_aligned"])
        self.assertEqual(a["eligible"],reversal_features(frame,"PUT",current)["eligible"])

    def test_future_bars_not_used(self):
        frame=self.frame()
        current=frame.index[-2]+pd.Timedelta(minutes=1,seconds=5)
        self.assertEqual(reversal_features(frame,"CALL",current),reversal_features(frame.iloc[:-1],"CALL",current))

    def test_stale_gap_and_missing_quote(self):
        frame=self.frame()
        current=frame.index[-1]+pd.Timedelta(minutes=1,seconds=5)
        self.assertEqual(reversal_features(frame,"PUT",current+pd.Timedelta(minutes=3))["state"],"unavailable")
        self.assertEqual(reversal_features(frame.drop(frame.index[-2]),"PUT",current)["state"],"unavailable")
        self.assertIsNone(reversal_features(frame,"PUT",current)["quote_aligned"])
