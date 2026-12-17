"""Synthetic-only tests: no real market data in source control."""
import unittest
import pandas as pd
from m5_recovery_review import review_m5

CUTOFF = "2026-12-18T03:00:00Z"
BOUNDARY = "2026-12-17T03:00:00Z"

def row(entry, *, green=True, score=90, atr=.02, expiry=5, direction="CALL",
        profile="technical-v2.1", outcome=None):
    e = pd.Timestamp(entry)
    target = e+pd.Timedelta(minutes=expiry)
    return dict(provider="twelvedata", ativo="FOREX:EURUSD", strategy_version=profile,
                candle_time=(e-pd.Timedelta(minutes=3)).isoformat(),
                observed_at=(e-pd.Timedelta(seconds=50)).isoformat(),
                registered_at=(e-pd.Timedelta(seconds=49)).isoformat(), direction=direction,
                expiration_minutes=expiry, entry_at=e.isoformat(), target_at=target.isoformat(),
                score=score, features={"metrics":{"rsi_1m":55,"atr_pct_1m":atr,
                    "atr_pct_5m":.03,"ema_gap_5m_atr":.5,"trend_consistency_5m":100,
                    "momentum_3m":.0001}}, status=outcome or ("ACERTO" if green else "ERRO"),
                entry_price=1.1, final_price=1.1+(.001 if green==(direction=="CALL") else -.001),
                evaluated_at=(target+pd.Timedelta(minutes=2)).isoformat())

def review(rows, **kwargs):
    return review_m5(rows, CUTOFF, BOUNDARY,
                     score_ceiling=kwargs.get("score_ceiling",95), atr_floor=kwargs.get("atr_floor",.015))

class M5ReviewTests(unittest.TestCase):
    def test_no_auto_promotion_even_with_positive_result(self):
        r=review([row("2026-12-17T10:00Z"), row("2026-12-17T10:10Z",green=False,score=98)])
        self.assertEqual(r["holdout"]["baseline"]["rate"],.5)
        self.assertEqual(r["holdout"]["candidate"]["rate"],1)
        self.assertEqual(r["holdout"]["coverage"],.5)
        self.assertEqual(r["holdout"]["rejected"]["red"],1)
        self.assertEqual(r["state"],"HOLD")
        self.assertFalse(r["signals_enabled"])
        self.assertFalse(r["promotion_allowed"])
        self.assertFalse(r["broker_verified"])
        self.assertIn("INSUFFICIENT_SELECTED_SAMPLE",r["blockers"])

    def test_m1_conflicts_are_not_m5_conflicts(self):
        r=review([row("2026-12-17T10:00Z"),
                  row("2026-12-17T10:00Z",expiry=1),
                  row("2026-12-17T10:00Z",expiry=1,direction="PUT")])
        self.assertEqual(r["audit"]["m1_excluded"],2)
        self.assertEqual(r["holdout"]["baseline"]["n"],1)
        self.assertNotIn("INTEGRITY_REVIEW_REQUIRED",r["blockers"])

    def test_duplicates_overlap_and_conflicts(self):
        a=row("2026-12-17T10:00Z")
        r=review([a,dict(a,strategy_version="experimental-balanced-v1"),
                  row("2026-12-17T10:02Z"),row("2026-12-17T10:10Z"),
                  row("2026-12-17T10:10Z",direction="PUT")])
        self.assertEqual(r["audit"]["overlap_excluded"],1)
        self.assertEqual(r["audit"]["opposed_windows"],1)
        self.assertIn("INTEGRITY_REVIEW_REQUIRED",r["blockers"])
        self.assertEqual(r["holdout"]["baseline"]["n"],1)

    def test_purge_and_no_future_labels(self):
        r=review([row("2026-12-17T02:56Z"),row("2026-12-17T10:00Z"),
                  row("2026-12-18T02:57Z")])
        self.assertEqual(r["history"]["baseline"]["n"],0)
        self.assertEqual(r["audit"]["boundary_purged"],1)
        self.assertEqual(r["holdout"]["baseline"]["n"],1)

    def test_fixed_cutoff_and_empty_selection(self):
        r=review([row("2026-12-17T10:00Z",score=95),row("2026-12-17T10:10Z",atr=.0149)])
        self.assertEqual(r["holdout"]["candidate"]["n"],0)
        self.assertIsNone(r["holdout"]["candidate"]["rate"])
        self.assertIsNone(r["holdout"]["delta"])
        self.assertIn("NO_HOLDOUT_IMPROVEMENT",r["blockers"])

    def test_atr_boundary_inclusive_and_score_ceiling_exclusive(self):
        r=review([row("2026-12-17T10:00Z",score=94.999,atr=.015)])
        self.assertEqual(r["holdout"]["coverage"],1)
        self.assertEqual(r["holdout_by_direction"]["CALL"]["candidate"]["n"],1)
        self.assertEqual(r["holdout_by_day"]["2026-12-17"]["candidate"]["n"],1)

    def test_invalid_parameters(self):
        for k,v in (("score_ceiling",float("nan")),("atr_floor",-1),("atr_floor",True)):
            with self.assertRaises(ValueError):
                review([],**{k:v})
        with self.assertRaises(ValueError):
            review_m5([], CUTOFF,"2026-12-17T04:00Z",score_ceiling=95,atr_floor=.015)
