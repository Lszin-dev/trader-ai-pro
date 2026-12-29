import unittest
import json
import pandas as pd
from exhaustion_lab import observe, KEY
from expiry_lab import _continuation


class Shadow(unittest.TestCase):
    def setUp(self):
        idx = pd.date_range("2026-12-29T13:45Z", periods=30, freq="min")
        self.f = pd.DataFrame(dict(open=1.,high=1.002,low=.998,close=1.),index=idx)
        self.f.loc[idx[-4:],"close"] = [1.0005,1.0009,1.0012,1.0014]
        self.r = dict(ativo="FOREX:EURUSD",provider="twelvedata",direction="CALL",
                      status="PENDENTE",expiration_minutes=1,eligible=True,features={},
                      candle_time=idx[-1],observed_at="2026-12-29T14:16:09Z",
                      entry_at="2026-12-29T14:17Z")

    def test_fading_and_age(self):
        result=observe(self.r,self.f)
        self.assertTrue(result["would_skip"])
        self.assertTrue(result["fading"])
        self.assertEqual(result["age_seconds"],69)
        json.dumps(result,allow_nan=False)

    def test_mirror_m5(self):
        self.f["close"]=2-self.f.close
        result=observe(dict(self.r,direction="PUT",expiration_minutes=5),self.f)
        self.assertTrue(result["would_skip"])

    def test_pullback(self):
        self.f.iloc[-1,3]=.9999
        self.assertTrue(observe(self.r,self.f)["would_skip"])

    def test_clean_continuation(self):
        self.f.iloc[-4:,3]=[1.0001,1.0004,1.0009,1.0016]
        self.assertFalse(observe(self.r,self.f)["would_skip"])

    def test_future_ignored(self):
        before=observe(self.r,self.f)
        self.f.loc[self.f.index[-1]+pd.Timedelta(minutes=1)]=[2,2,2,2]
        self.assertEqual(before,observe(self.r,self.f))

    def test_invalid(self):
        for frame in (self.f.iloc[:-1], self.f.drop(self.f.index[-3]),pd.concat([self.f,self.f])):
            self.assertEqual(observe(self.r,frame)["state"],"unavailable")
        for change in [dict(status="ERRO"),dict(direction="bad"),dict(observed_at=self.r["entry_at"]),
                       dict(candle_time="2026-12-29T14:14"),dict(ativo="OTC")]:
            self.assertEqual(observe(dict(self.r,**change),self.f)["state"],"unavailable")

    def test_no_reclassification(self):
        _continuation([self.r],self.f)
        self.assertTrue(self.r["features"][KEY]["would_skip"])
        self.assertTrue(self.r["eligible"])
        update={"status":"ERRO"}
        _continuation([self.r],self.f,update,self.r["entry_at"])
        self.assertEqual(update,{"status":"ERRO"})
