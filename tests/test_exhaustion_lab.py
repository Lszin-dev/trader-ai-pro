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

    def test_five_bodies_both_sides(self):
        self.f.iloc[-5,3]=1.0001
        for side in ("CALL","PUT"):
            result=observe(dict(self.r,direction=side),self.f)
            self.assertEqual(result["consecutive_bodies_capped_10"],5)
            self.f["close"]=2-self.f.close

    def test_doji_breaks_run(self):
        self.f.iloc[-2,3]=1.
        self.assertEqual(observe(self.r,self.f)["consecutive_bodies_capped_10"],1)

    def test_capped_streak(self):
        self.f.iloc[-11:,3]=1.0002
        self.assertEqual(observe(self.r,self.f)["consecutive_bodies_capped_10"],10)

    def test_separate_context_before_insert(self):
        from exhaustion_lab import record_with_context
        from unittest.mock import Mock
        shared={"profile":"exploratorio"}
        a=dict(self.r,features=shared,score=95)
        b=dict(a,expiration_minutes=5)
        c=dict(a,direction="PUT")
        save=Mock(return_value="ok")
        self.assertEqual(record_with_context([a,b,c],self.f,save),"ok")
        save.assert_called_once()
        self.assertEqual(a["features"][KEY]["consecutive_bodies_capped_10"],4)
        self.assertEqual(c["features"][KEY]["consecutive_bodies_capped_10"],0)
        self.assertNotIn(KEY,b["features"])
        self.assertEqual((a["score"],a["eligible"],a["features"]["profile"]),(95,True,"exploratorio"))

    def test_no_revision_or_double_write(self):
        from exhaustion_lab import record_with_context
        from unittest.mock import Mock, patch
        frozen=dict(self.r,features={KEY:{"state":"unavailable"}})
        saved=Mock()
        with patch("exhaustion_lab.observe",side_effect=RuntimeError):
            record_with_context([self.r,frozen],self.f,saved)
        saved.assert_called_once()
        self.assertEqual(self.r["features"],{})
        self.assertEqual(frozen["features"][KEY],{"state":"unavailable"})

    def test_recorder_failure_propagates(self):
        from exhaustion_lab import record_with_context
        from unittest.mock import Mock
        save=Mock(side_effect=RuntimeError)
        with self.assertRaises(RuntimeError):
            record_with_context([self.r],self.f,save)
        save.assert_called_once()
