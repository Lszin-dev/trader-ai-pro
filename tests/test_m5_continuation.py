import unittest
from copy import deepcopy
import pandas as pd
from m5_continuation import observe,measure,annotate,KEY,MIN
from research import create_trials


class Continuation(unittest.TestCase):
    def setUp(self):
        self.t=pd.Timestamp("2026-12-24T15:03Z")
        idx=pd.date_range(self.t-18*MIN,periods=24,freq="min")
        self.p=pd.Series([1+i/10000 for i in range(24)],index=idx)
        self.row=create_trials("twelvedata","FOREX:EURUSD",self.t-3*MIN,
            self.t-MIN+pd.Timedelta(seconds=4),"CALL",80,{"eligible":False})[1]
        self.now=self.t+6*MIN

    def bars(self,p):
        return pd.DataFrame(dict(open=p,close=p,high=p,low=p))

    def test_both_sides(self):
        for side,p in (("CALL",self.p),("PUT",2-self.p)):
            r=dict(self.row,direction=side)
            self.assertTrue(observe(r,self.bars(p))["candidate"])
            self.assertTrue(measure(r,self.bars(p),self.now)["strict_five"])
            self.assertFalse(observe(r,self.bars(2-p))["candidate"])

    def test_ignore_future_and_incomplete(self):
        before=observe(self.row,self.bars(self.p))
        self.p.iloc[16:]=0.5
        self.assertEqual(before,observe(self.row,self.bars(self.p)))
        self.assertEqual(before["lag_seconds"],64)

    def test_spike_and_flat(self):
        self.p[:]=1.
        self.assertFalse(observe(self.row,self.bars(self.p))["candidate"])
        self.p.iloc[13:16]=[1.0001,1.0002,1.002]
        self.assertFalse(observe(self.row,self.bars(self.p))["candidate"])

    def test_gap_duplicate_stale(self):
        for p in (self.p.drop(self.p.index[3]),pd.concat([self.p,self.p]).sort_index()):
            r=deepcopy(self.row)
            annotate(r,self.bars(p))
            self.assertEqual(r["features"][KEY],{"state":"unavailable"})
        with self.assertRaises(ValueError):
            observe(dict(self.row,candle_time=self.t-4*MIN),self.bars(self.p))

    def test_green_after_retracement(self):
        self.p.iloc[-4]=self.p.iloc[-6]-0.0002
        bars=self.bars(self.p)
        bars.loc[bars.index[-1],"low"]=0.1
        m=measure(self.row,bars,self.now)
        self.assertGreater(m["final_pips"],0)
        self.assertFalse(m["strict_five"])
        self.assertFalse(m["ahead_each_minute"])
        self.assertEqual(m["adverse_pips"],2)
        self.assertEqual(m["positive_minutes"],4)

    def test_separation(self):
        r=deepcopy(self.row)
        bars=self.bars(self.p)
        annotate(r,bars)
        frozen=deepcopy(r)
        self.assertFalse(r["features"]["eligible"])
        update={"status":"ACERTO","features":dict(r["features"],other=True)}
        annotate(r,bars,update,self.now)
        self.assertEqual(frozen,r)
        self.assertTrue(update["features"]["m5_path_v1"]["strict_five"])
        self.assertTrue(update["features"]["other"])
        self.assertEqual(update["status"],"ACERTO")
        with self.assertRaises(ValueError):
            measure(r,bars,self.now-MIN)

    def test_m1_and_unobserved_unchanged(self):
        r=dict(self.row,expiration_minutes=1)
        annotate(r,self.bars(self.p))
        self.assertNotIn(KEY,r["features"])
        u={"status":"ERRO"}
        annotate(self.row,self.bars(self.p),u,self.now)
        self.assertEqual(u,{"status":"ERRO"})

    def test_cycle_persists_path_only_in_features(self):
        from expiry_lab import run_lab_cycle
        from unittest.mock import MagicMock,patch
        bars=self.bars(self.p)
        row=deepcopy(self.row)
        annotate(row,bars)
        db=MagicMock()
        q=db.table.return_value
        q.select.return_value.eq.return_value.eq.return_value.eq.return_value.lte.return_value.order.return_value.limit.return_value.execute.return_value.data=[row]
        with patch("expiry_lab.record_independent",return_value=0):
            run_lab_cycle("FOREX:EURUSD",bars,[],{},client=db,now=self.now)
        saved=q.update.call_args.args[0]
        self.assertEqual(saved["status"],"ACERTO")
        self.assertEqual(saved["features"][KEY],row["features"][KEY])
        self.assertTrue(saved["features"]["m5_path_v1"]["strict_five"])
        self.assertNotIn("eligible",saved)

    def pullback(self):
        p=self.p.copy()
        p.iloc[11:16]=[1.0009,1.0008,1.0007,1.0009,1.0011]
        return p

    def trial(self,p,side="CALL"):
        from m5_continuation import resumption
        return resumption(dict(self.row,direction=side),self.bars(p))

    def test_pullback_symmetry(self):
        p=self.pullback()
        for side,prices in (("CALL",p),("PUT",2-p)):
            x=self.trial(prices,side)
            self.assertTrue(x["candidate"])
            self.assertTrue(x["stale"])
            self.assertFalse(x["training_allowed"] or x["broker_verified"])

    def test_no_pullback_or_flat(self):
        self.assertFalse(self.trial(self.p)["candidate"])
        self.assertFalse(self.trial(self.p*0+1)["candidate"])

    def test_deep_pullback(self):
        p=self.pullback()
        for idx in (11,12,13):
            p=self.pullback()
            p.iloc[idx]=1.0004
            self.assertFalse(self.trial(p)["candidate"])

    def test_rebound_spike_or_incomplete(self):
        for end in (1.002,1.00095,1.0008):
            p=self.pullback()
            p.iloc[15]=end
            self.assertFalse(self.trial(p)["candidate"])

    def test_recovery_no_peeking(self):
        p=self.pullback()
        before=self.trial(p)
        p.iloc[16:]=0.5
        self.assertEqual(before,self.trial(p))

    def test_missing_and_duplicate_bars(self):
        p=self.pullback()
        for broken in (p.drop(p.index[3]),pd.concat([p,p]).sort_index()):
            with self.assertRaises(ValueError):
                self.trial(broken)

    def test_frozen_pair_survives_settlement(self):
        from m5_continuation import RESUMPTION
        row=deepcopy(self.row)
        annotate(row,self.bars(self.pullback()))
        frozen=deepcopy(row)
        annotate(row,self.bars(self.p))
        self.assertEqual(row,frozen)
        update={"status":"ERRO"}
        annotate(row,self.bars(self.p),update,self.now)
        self.assertTrue(update["features"][RESUMPTION]["candidate"])
        self.assertEqual(update["status"],"ERRO")
        self.assertFalse(row["features"]["eligible"])
