import unittest
import pandas as pd
from backtest import replay, summarize

class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.frame=pd.DataFrame({"open":1.1,"high":1.1002,"low":1.0998,"close":1.1},
            index=pd.date_range("2026-12-08T12:00:00Z",periods=270,freq="min"))
    def test_future_price_not_used_by_analyzer(self):
        calls=[]
        def analyzer(m1,m5):
            calls.append(m1.index[-1])
            self.assertLess(m1.close.max(),1.2)
            self.assertLess(m5.close.max(),1.2)
            return {"signal":"CALL" if len(calls)<=2 else "AGUARDAR","score":80}
        # The entry/exit price changes after the first two observations.
        frame=self.frame.copy()
        future=frame.index[253]
        frame.loc[future:,["open","high","low","close"]]=[1.2,1.2002,1.1998,1.2]
        # Assert only on the observations that generate the trial.
        calls.clear()
        def bounded(m1,m5):
            if len(calls)<2:
                return analyzer(m1,m5)
            return {"signal":"AGUARDAR"}
        trials=replay(frame,scan_minutes=1,lookback=250,analyzer=bounded)
        self.assertEqual(len(trials),2)
        self.assertTrue(all(pd.Timestamp(t)>calls[-1] for t in trials.entry))
        self.assertEqual(set(trials.expiration),{1,5})
    def test_missing_exit_not_substituted(self):
        calls=[]
        def analyzer(m1,m5):
            calls.append(1)
            return {"signal":"CALL" if len(calls)<=2 else "AGUARDAR"}
        frame=self.frame.drop(self.frame.index[257])
        trials=replay(frame,scan_minutes=1,lookback=250,analyzer=analyzer)
        self.assertEqual(list(trials.expiration),[1])
        self.assertEqual(summarize(trials)["5"]["sample_size"],0)
        self.assertIsNone(summarize(trials)["5"]["win_rate_excluding_ties"])
