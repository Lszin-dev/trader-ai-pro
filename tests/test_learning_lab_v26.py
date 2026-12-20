import unittest
from datetime import timedelta
import pandas as pd
from learning_lab import prepare,build_report,fit,refresh_if_due

def row(entry,expiry=1,green=True,profile="technical-v2.1"):
    entry=pd.Timestamp(entry)
    return {"provider":"twelvedata","ativo":"FOREX:EURUSD","strategy_version":profile,
            "direction":"CALL","expiration_minutes":expiry,"entry_at":entry.isoformat(),
            "target_at":(entry+pd.Timedelta(minutes=expiry)).isoformat(),
            "candle_time":(entry-pd.Timedelta(minutes=2)).isoformat(),
            "observed_at":(entry-pd.Timedelta(seconds=50)).isoformat(),
            "registered_at":(entry-pd.Timedelta(seconds=40)).isoformat(),
            "evaluated_at":(entry+pd.Timedelta(minutes=expiry+2)).isoformat(),
            "score":80,"features":{"metrics":{"rsi_1m":55,"atr_pct_1m":0.01,"atr_pct_5m":0.02,"ema_gap_5m_atr":0.5,"trend_consistency_5m":100,"momentum_3m":0.0001}},
            "status":"ACERTO" if green else "ERRO","entry_price":1.1,"final_price":1.1001 if green else 1.0999}

class LearningTests(unittest.TestCase):
    def setUp(self):
        self.t=pd.Timestamp("2026-12-01T12:00:00Z")
        self.cutoff=pd.Timestamp("2026-12-10T03:00:00Z")
    def test_dedup(self):
        r=row(self.t)
        data,a=prepare([r,dict(r,strategy_version="experimental-balanced-v1")],self.cutoff)
        self.assertEqual(len(data),1)
        self.assertEqual(a["raw_rows"],2)
    def test_conflict(self):
        self.assertEqual(len(prepare([row(self.t),row(self.t,green=False,profile="experimental-balanced-v1")],self.cutoff)[0]),0)
    def test_late_label(self):
        self.assertEqual(len(prepare([dict(row(self.t),evaluated_at=self.cutoff.isoformat())],self.cutoff)[0]),0)
    def test_future_registration(self):
        self.assertEqual(len(prepare([dict(row(self.t),registered_at=self.t.isoformat())],self.cutoff)[0]),0)
    def test_small_sample_not_fit(self):
        report=build_report([row(self.t)],self.cutoff)
        self.assertEqual(report["horizons"]["1"]["state"],"insufficient_sample")
        self.assertEqual(report["horizons"]["5"]["usable"],0)
    def test_fit_and_chronological_holdout(self):
        rows=[row(self.t+pd.Timedelta(days=d,minutes=i*6),green=(i%2==0)) for d in range(8) for i in range(30)]
        report=build_report(rows,self.cutoff)
        m=report["horizons"]["1"]
        self.assertEqual(m["state"],"retrospective_only")
        self.assertEqual(m["train_n"],180)
        self.assertEqual(m["test_n"],60)
        self.assertEqual(m["test_start"],"2026-12-07")
        self.assertTrue(0<=m["model_brier"]<=1)
    def test_no_future_label_in_train(self):
        rows=[row(self.t+pd.Timedelta(days=d,minutes=i*6),green=(i%2==0)) for d in range(8) for i in range(30)]
        rows[0]["evaluated_at"]="2026-12-07T12:00:00Z"
        m=build_report(rows,self.cutoff)["horizons"]["1"]
        self.assertEqual(m["purged"],1)
        self.assertEqual(m["train_n"],179)
    def test_opposite_directions_same_window_excluded(self):
        call=row(self.t)
        put=dict(row(self.t,green=False,profile="experimental-balanced-v1"),direction="PUT",status="ACERTO")
        data,audit=prepare([call,put],self.cutoff)
        self.assertEqual(len(data),0)
        self.assertEqual(audit["opposed_windows"],1)
        self.assertEqual(audit["excluded_groups"],2)

    def test_one_sided_test_not_fit(self):
        rows=[row(self.t+pd.Timedelta(days=d,minutes=i*6),green=(i%2==0 if d<6 else True)) for d in range(8) for i in range(30)]
        m=build_report(rows,self.cutoff)["horizons"]["1"]
        self.assertEqual(m["state"],"insufficient_sample")
        self.assertIn("INSUFFICIENT_TEST_CLASSES",m["blockers"])
        self.assertEqual(m["test_minority_n"],0)
        self.assertNotIn("model_accuracy",m)

    def test_readiness_explains_missing_history(self):
        m=build_report([row(self.t)],self.cutoff)["horizons"]["1"]
        self.assertIn("INSUFFICIENT_DAYS",m["blockers"])
        self.assertEqual(m["usable"],1)

    def test_overlapping_windows_do_not_inflate_m5(self):
        rows=[row(self.t+pd.Timedelta(minutes=i),expiry=5,green=i%2==0) for i in range(10)]
        m=build_report(rows,self.cutoff)["horizons"]["5"]
        self.assertEqual(m["usable"],2)
        self.assertEqual(m["overlap_excluded"],8)
        self.assertEqual(m["greens"],1)
        self.assertEqual(sum(x["green"]+x["red"] for x in m["study"] if x["dimension"]=="direction"),2)

    def test_conflicts_block_training(self):
        rows=[row(self.t+pd.Timedelta(days=d,minutes=i*6),green=i%2==0) for d in range(8) for i in range(30)]
        rows.append(row(self.t,green=False,profile="experimental-balanced-v1"))
        report=build_report(rows,self.cutoff)
        self.assertEqual(report["audit"]["conflicting_groups"],1)
        self.assertEqual(report["horizons"]["1"]["blockers"],["INTEGRITY_REVIEW_REQUIRED"])
        self.assertNotIn("model_accuracy",report["horizons"]["1"])
        self.assertFalse(report["promotion_allowed"])

    def test_scheduled_close_grace_and_reopening_guard(self):
        from learning_lab import study_cutoff
        from iq_digital_sessions import load_schedule
        from session_fixture_dec13 import SCHEDULE
        cal=load_schedule(SCHEDULE)
        self.assertIsNone(study_cutoff("2026-12-15T16:35:00-03:00",cal))
        self.assertEqual(study_cutoff("2026-12-15T18:00:00-03:00",cal),pd.Timestamp("2026-12-15T19:40:00Z"))
        self.assertIsNone(study_cutoff("2026-12-15T22:50:00-03:00",cal))
        self.assertIsNone(study_cutoff("2026-12-15T23:00:00-03:00",cal))
        self.assertIsNone(study_cutoff("2026-12-20T18:00:00-03:00",cal))

    def test_refresh_only_once_per_day_and_never_in_open_session(self):
        from unittest.mock import patch
        import learning_lab as lab
        from session_fixture_dec13 import SCHEDULE
        from iq_digital_sessions import load_schedule
        guard=patch("iq_digital_sessions.load_schedule",return_value=load_schedule(SCHEDULE))
        guard.start()
        self.addCleanup(guard.stop)
        with patch.object(lab,"_ATTEMPT_DAY",None),patch.object(lab,"REPORT",{}),patch("learning_lab.fetch_rows",return_value=[]) as fetch:
            lab.refresh_if_due("2026-12-15T10:00:00-03:00",client=object())
            fetch.assert_not_called()
            a=lab.refresh_if_due("2026-12-15T18:00:00-03:00",client=object())
            b=lab.refresh_if_due("2026-12-15T19:00:00-03:00",client=object())
            self.assertEqual(fetch.call_count,1)
            self.assertEqual(a,b)
            self.assertEqual(a["market_requests"],0)
            self.assertFalse(a["live_predictions_enabled"])
