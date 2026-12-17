"""Synthetic, chronological challenger selection; no source quotes."""
import unittest
import pandas as pd
from horizon_challenger_review import review_horizons

TRAIN_END="2026-12-10T03:00:00Z"
HOLDOUT="2026-12-12T03:00:00Z"
CUTOFF="2026-12-14T03:00:00Z"

def event(entry, expiry, direction="CALL", good=True, low_score=True):
    e=pd.Timestamp(entry)
    t=e+pd.Timedelta(minutes=expiry)
    sign=1 if direction=="CALL" else -1
    return dict(provider="twelvedata",ativo="FOREX:EURUSD",strategy_version="technical-v2.1",
        entry_at=e.isoformat(),target_at=t.isoformat(),candle_time=(e-pd.Timedelta(minutes=3)).isoformat(),
        observed_at=(e-pd.Timedelta(seconds=50)).isoformat(),registered_at=(e-pd.Timedelta(seconds=49)).isoformat(),
        evaluated_at=(t+pd.Timedelta(minutes=2)).isoformat(),expiration_minutes=expiry,direction=direction,
        score=90 if low_score else 99,entry_price=1.1,final_price=1.1+sign*(.001 if good else -.001),
        status="ACERTO" if good else "ERRO",features={"metrics":{"rsi_1m":55 if direction=="CALL" else 45,
        "atr_pct_1m":.02,"atr_pct_5m":.03,"ema_gap_5m_atr":.5,"trend_consistency_5m":100,
        "momentum_3m":sign*.0001}})

def sample(flip_holdout=False):
    rows=[]
    for day in [2,3,4,5,6,7,10,11,12,13]:
        for i in range(12):
            time=pd.Timestamp(f"2026-12-{day:02}T12:00Z")+pd.Timedelta(minutes=10*i)
            low=i<6
            good=not low if flip_holdout and day>=12 else low
            rows += [event(time,1,good=good,low_score=low),
                     event(time,5,direction="PUT",good=good,low_score=low)]
    return rows

class ChallengerTests(unittest.TestCase):
    def review(self,rows):
        return review_horizons(rows,CUTOFF,TRAIN_END,HOLDOUT)

    def test_no_future_label_selection(self):
        a,b=self.review(sample()),self.review(sample(True))
        for key in ("M1","M5_PUT"):
            x,y=a["segments"][key],b["segments"][key]
            self.assertEqual(x["chosen"],"score_below_95")
            self.assertEqual(x["chosen"],y["chosen"])
            self.assertEqual(x["candidate_reports"],y["candidate_reports"])
            self.assertEqual(x["holdout_comparison"]["selected"]["rate"],1)
            self.assertEqual(y["holdout_comparison"]["selected"]["rate"],0)
            self.assertIn("NO_HOLDOUT_IMPROVEMENT",y["blockers"])
        self.assertFalse(a["promotion_allowed"])
        self.assertFalse(a["signals_enabled"])

    def test_segment_separation_and_conflicts(self):
        rows=sample()
        rows.append(event("2026-12-12T12:00Z",5,direction="CALL"))
        r=self.review(rows)
        self.assertIn("INTEGRITY_REVIEW_REQUIRED",r["segments"]["M5_PUT"]["blockers"])
        self.assertNotIn("INTEGRITY_REVIEW_REQUIRED",r["segments"]["M1"]["blockers"])
        self.assertEqual(r["segments"]["M1"]["audit"]["raw_rows"],120)
        self.assertEqual(r["segments"]["M5_PUT"]["audit"]["opposed_windows"],1)

    def test_no_candidate_on_insufficient_history(self):
        r=self.review([event("2026-12-12T12:00Z",1)])
        self.assertIsNone(r["segments"]["M1"]["chosen"])
        self.assertIn("INSUFFICIENT_HISTORY",r["segments"]["M1"]["blockers"])
        self.assertFalse(r["broker_verified"])
        self.assertEqual(r["market_requests"],0)

    def test_no_candidate_without_history_improvement(self):
        rows=[event(pd.Timestamp(f"2026-12-{day:02}T12:00Z")+pd.Timedelta(minutes=10*i),1)
              for day in [2,3,4,5,6,7] for i in range(12)]
        r=self.review(rows)
        self.assertIn("NO_STABLE_HISTORY_CHALLENGER",r["segments"]["M1"]["blockers"])

    def test_split_boundary_is_strict(self):
        with self.assertRaises(ValueError):
            review_horizons([],CUTOFF,"2026-12-10T04:00Z",HOLDOUT)
        with self.assertRaises(ValueError):
            review_horizons([],CUTOFF,HOLDOUT,TRAIN_END)
