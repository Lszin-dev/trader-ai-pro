"""Synthetic accuracy lab tests. No broker or production data."""
import unittest
from dataclasses import replace
import pandas as pd
from iq_mcp_accuracy_lab import Trial, build_report
from iq_mcp_feed import IQMarketDataError

START=pd.Timestamp("2026-01-01T12:00:00Z")
END=START+pd.Timedelta(days=20)
CUTOFF=END+pd.Timedelta(minutes=10)


def trial(i=0, *, day=0, expiry=1, direction="CALL", decision="ACCEPTED",
          final="1.1001", profile="strict-v1", product="digital", asset="EUR/USD (OTC)"):
    entry=START+pd.Timedelta(days=day,minutes=i+1)
    target=entry+pd.Timedelta(minutes=expiry)
    return Trial(product,asset,profile,expiry,direction if decision!="NO_CANDIDATE" else None,
                 decision,"FILTER" if decision!="ACCEPTED" else "RULES_AGREE",
                 (entry-pd.Timedelta(seconds=10)).isoformat(),entry.isoformat(),target.isoformat(),
                 "1.1000" if decision=="ACCEPTED" and final is not None else None,
                 final if decision=="ACCEPTED" else None,
                 (target+pd.Timedelta(seconds=2)).isoformat() if decision=="ACCEPTED" and final is not None else None)


def report(rows,**kwargs):
    return build_report(rows,test_start=kwargs.get("test_start",START),
                        test_end=kwargs.get("test_end",END),as_of=kwargs.get("as_of",CUTOFF))


def metrics(rows,**kwargs):
    return report(rows,**kwargs)["groups"][0]["metrics"]


class AccuracyLabTests(unittest.TestCase):
    def test_all_outcomes_and_coverage(self):
        rows=[trial(0),trial(1,final="1.0999"),trial(2,final="1.1000"),
              trial(3,decision="CANCELLED"),trial(4,decision="NO_CANDIDATE"),trial(5,final=None)]
        m=metrics(rows)
        self.assertEqual((m["green"],m["red"],m["ties"],m["pending"],m["cancelled"],m["no_candidate"]),(1,1,1,1,1,1))
        self.assertEqual(m["green_rate"],0.5)
        self.assertAlmostEqual(m["coverage"],4/6)
        self.assertEqual(m["cancel_reasons"],{"FILTER":1})

    def test_put_direction(self):
        m=metrics([trial(0,direction="PUT",final="1.0999"),
                   trial(1,direction="PUT",final="1.1001")])
        self.assertEqual((m["green"],m["red"]),(1,1))

    def test_duplicate_and_conflict(self):
        a=trial()
        self.assertEqual(report([a,a])["duplicates_removed"],1)
        with self.assertRaises(IQMarketDataError):
            report([a,replace(a,final_price="1.0000")])

    def test_profiles_markets_and_horizons_separate(self):
        rows=[trial(),trial(profile="baseline-v1"),trial(expiry=5),
              trial(asset="EUR/USD"),trial(asset="EUR/USD",product="forex")]
        r=report(rows)
        self.assertEqual(len(r["groups"]),5)
        self.assertEqual(r["unique_opportunities"],5)
        self.assertTrue(all(g["metrics"]["opportunities"]==1 for g in r["groups"]))

    def test_small_perfect_sample_not_target(self):
        m=metrics([trial(i) for i in range(10)])
        self.assertEqual(m["green_rate"],1.0)
        self.assertFalse(m["target_point_reached"])
        self.assertFalse(m["sample_sufficient_for_review"])

    def test_large_synthetic_target_never_promotes(self):
        rows=[trial(i,day=d,final="1.1001" if i<16 else "1.0999")
              for d in range(10) for i in range(20)]
        r=report(rows)
        m=r["groups"][0]["metrics"]
        self.assertEqual(m["green_rate"],0.8)
        self.assertTrue(m["sample_sufficient_for_review"])
        self.assertTrue(m["target_point_reached"])
        self.assertFalse(r["promotion_allowed"])
        self.assertFalse(r["broker_verified"])

    def test_overlapping_5m_windows_not_independent(self):
        m=metrics([trial(i,expiry=5) for i in range(10)])
        self.assertEqual(m["decisive"],10)
        self.assertEqual(m["nonoverlap_decisive"],2)
        self.assertFalse(m["independence_established"])

    def test_pending_window_not_skipped_for_later_outcome(self):
        m=metrics([trial(0,expiry=5,final=None),trial(1,expiry=5)])
        self.assertEqual(m["decisive"],1)
        self.assertEqual(m["nonoverlap_decisive"],0)

    def test_late_result_pending_at_cutoff(self):
        a=replace(trial(),evaluated_at=(CUTOFF+pd.Timedelta(seconds=1)).isoformat())
        self.assertEqual(metrics([a])["pending"],1)

    def test_exclude_predeclared_window_crossing(self):
        a=trial(-1)
        self.assertEqual(report([a])["unique_opportunities"],0)

    def test_temporal_and_price_validation(self):
        a=trial()
        for b in (replace(a,decision_at=a.entry_at),replace(a,evaluated_at=a.entry_at),
                  replace(a,target_at=a.entry_at),replace(a,entry_price="NaN"),
                  replace(a,source="broker"),replace(a,final_price=None)):
            with self.subTest(b=b), self.assertRaises(IQMarketDataError):
                report([b])

    def test_cancelled_cannot_have_outcome(self):
        with self.assertRaises(IQMarketDataError):
            report([replace(trial(),decision="CANCELLED")])

    def test_directions_and_brt_hours(self):
        g=report([trial(),trial(1,direction="PUT")])["groups"][0]
        self.assertEqual(g["directions"]["CALL"]["green"],1)
        self.assertEqual(g["directions"]["PUT"]["red"],1)
        self.assertIn("9",g["hours_brt"])


if __name__=="__main__":
    unittest.main()
