"""Safety and prospective-quality regression tests (synthetic prices only)."""
import unittest
import pandas as pd
from digital_publication_guard import digital_publication_enabled,digital_publication_state
from signal_quality_lab import study_quality, observe_fetch_freshness


class QualitySafetyTests(unittest.TestCase):
    def setUp(self):
        self.now=pd.Timestamp("2026-12-08T12:05:10Z")
        idx=pd.date_range(end=self.now.floor("min")-pd.Timedelta(minutes=1),periods=200,freq="min")
        self.frame=pd.DataFrame({"open":1.1000,"high":1.1002,"low":1.0998,"close":1.1000},index=idx)
        self.quote={"valid":True,"cached":False,"provider":"twelvedata",
                    "quote_timestamp":self.now.isoformat(),"price":1.1001}
        self.good={"state":"observed","eligible":True}
    def measure(self,expiry=1,frame=None,quote=None,direction="CALL",reversal=None,extension=None):
        return study_quality(self.frame if frame is None else frame,direction,self.now,
                             self.quote if quote is None else quote,
                             self.good if reversal is None else reversal,
                             self.good if extension is None else extension,expiry)
    def test_default_publication_blocked(self):
        for env in ({},{"DIGITAL_RESEARCH_ONLY":"true"},{"DIGITAL_RESEARCH_ONLY":"typo"}):
            self.assertFalse(digital_publication_enabled(env))
            self.assertTrue(digital_publication_state(env)["research_only"])
        self.assertTrue(digital_publication_enabled({"DIGITAL_RESEARCH_ONLY":"false"}))
        self.assertFalse(digital_publication_state({})["broker_verified"])
    def test_m1_valid_fresh_directional_quote(self):
        self.assertTrue(self.measure()["eligible"])
    def test_m1_reversed_or_overextended_quote(self):
        for price in (1.0999,1.1010):
            self.assertFalse(self.measure(quote=dict(self.quote,price=price))["eligible"])
    def test_put_symmetric(self):
        self.assertTrue(self.measure(direction="PUT",quote=dict(self.quote,price=1.0999))["eligible"])
        self.assertFalse(self.measure(direction="PUT")["eligible"])
    def test_m5_requires_both_observed_guards(self):
        self.assertTrue(self.measure(expiry=5)["eligible"])
        self.assertFalse(self.measure(expiry=5,reversal={"state":"observed","eligible":False})["eligible"])
        self.assertFalse(self.measure(expiry=5,extension={"state":"observed","eligible":False})["eligible"])
        self.assertIsNone(self.measure(expiry=5,extension={})["eligible"])
    def test_stale_missing_bar(self):
        self.assertIsNone(self.measure(frame=self.frame.iloc[:-1])["eligible"])
    def test_gap_in_recent_history(self):
        self.assertIsNone(self.measure(frame=self.frame.drop(self.frame.index[-10]))["eligible"])
    def test_stale_cached_future_wrong_source(self):
        variants=[dict(self.quote,quote_timestamp=(self.now-pd.Timedelta(seconds=11)).isoformat()),
                  dict(self.quote,cached=True),dict(self.quote,provider="other"),
                  dict(self.quote,quote_timestamp=(self.now+pd.Timedelta(seconds=1)).isoformat())]
        for q in variants:
            self.assertIsNone(self.measure(quote=q)["eligible"])
    def test_invalid_prices_fail_closed(self):
        for p in (float("nan"),float("inf"),0):
            self.assertIsNone(self.measure(quote=dict(self.quote,price=p))["eligible"])
    def test_unavailable_never_counted_as_rejected(self):
        self.assertEqual(self.measure(quote={})["state"],"unavailable")
        self.assertIsNone(self.measure(quote={})["eligible"])
        self.assertFalse(self.measure()["broker_verified"])

    def test_diagnostic_reasons_keep_unavailable_distinct(self):
        cases=[
            (dict(frame=self.frame.tail(100)),"INSUFFICIENT_M1_HISTORY"),
            (dict(frame=self.frame.iloc[:-1]),"M1_CLOSE_TIME_MISMATCH"),
            (dict(quote={}),"QUOTE_MISSING_OR_INVALID"),
            (dict(quote=dict(self.quote,cached=True)),"QUOTE_CACHED"),
            (dict(quote=dict(self.quote,provider="other")),"QUOTE_WRONG_SOURCE"),
            (dict(quote=dict(self.quote,quote_timestamp=(self.now+pd.Timedelta(seconds=1)).isoformat())),"QUOTE_OUTSIDE_WINDOW"),
            (dict(quote=dict(self.quote,price=float("nan"))),"QUOTE_INVALID_PRICE"),
            (dict(expiry=5,extension={}),"EXTENSION_DIAGNOSTIC_MISSING"),
        ]
        for kwargs,reason in cases:
            with self.subTest(reason=reason):
                result=self.measure(**kwargs)
                self.assertEqual(result["reason"],reason)
                self.assertEqual(result["state"],"unavailable")
                self.assertIsNone(result["eligible"])
                self.assertFalse(result["broker_verified"])

    def test_diagnostic_does_not_change_eligibility(self):
        self.assertEqual(self.measure()["reason"],"CHECKS_PASSED")
        r=self.measure(quote=dict(self.quote,price=1.0999))
        self.assertEqual(r["reason"],"CHECKS_NOT_PASSED")
        self.assertFalse(r["eligible"])

    def test_m1_mismatch_exposes_lag_without_relaxing_guard(self):
        result=self.measure(expiry=5,frame=self.frame.iloc[:-1])
        self.assertEqual(result["state"],"unavailable")
        self.assertEqual(result["reason"],"M1_CLOSE_TIME_MISMATCH")
        self.assertIsNone(result["eligible"])
        self.assertEqual(result["candle_close_lag_seconds"],60)
        self.assertEqual(result["candle_age_seconds"],70)
        self.assertEqual(result["expected_m1_close"],"2026-12-08T12:05:00+00:00")
        self.assertEqual(result["actual_m1_close"],"2026-12-08T12:04:00+00:00")

    def test_fetch_boundary_freshness_does_not_hide_older_candles(self):
        result=observe_fetch_freshness(self.frame.iloc[:-1],
                self.now-pd.Timedelta(seconds=3), self.now)
        self.assertEqual(result["state"],"observed")
        self.assertEqual(result["fetch_duration_seconds"],3)
        self.assertEqual(result["lag_at_fetch_start_seconds"],60)
        self.assertEqual(result["lag_at_fetch_end_seconds"],60)
        self.assertEqual(result["age_at_fetch_end_seconds"],70)
        self.assertFalse(result["broker_verified"])

    def test_fetch_freshness_detects_boundary_crossing(self):
        result=observe_fetch_freshness(self.frame.iloc[:-1],
                self.now-pd.Timedelta(seconds=12), self.now)
        self.assertEqual(result["lag_at_fetch_start_seconds"],0)
        self.assertEqual(result["lag_at_fetch_end_seconds"],60)

    def test_fetch_freshness_rejects_bad_times(self):
        self.assertEqual(observe_fetch_freshness(self.frame,self.now,self.now-pd.Timedelta(seconds=1))["state"],"unavailable")
        self.assertEqual(observe_fetch_freshness(self.frame,"2026-12-08 12:05",self.now)["state"],"unavailable")
