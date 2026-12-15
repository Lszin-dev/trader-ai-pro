import unittest
from datetime import datetime, timezone
from decimal import Decimal
from quality_audit import signed_pips, extension_hypothesis, ws_comparison

class QualityAuditTests(unittest.TestCase):
    def setUp(self):
        self.row={"ativo":"FOREX:EURUSD","provider":"twelvedata","direction":"PUT",
                  "entry_at":"2026-12-03T12:00:00Z","target_at":"2026-12-03T12:01:00Z"}
        self.now=datetime(2026,12,3,12,2,tzinfo=timezone.utc)
        self.samples=[{"timestamp":self.row["entry_at"],"price":"1.10000","receive_lag_seconds":2},
                      {"timestamp":self.row["target_at"],"price":"1.09995","receive_lag_seconds":3}]
    def test_decimal_margin_and_direction(self):
        self.assertEqual(signed_pips("FOREX:EURUSD","PUT","1.1","1.09995"),Decimal("0.5"))
        self.assertEqual(signed_pips("FOREX:EURUSD","CALL","1.1","1.09995"),Decimal("-0.5"))
        self.assertIsNone(signed_pips("FOREX:USDJPY","PUT","1.1","1.0"))
    def test_extension_missing_and_boundary(self):
        self.assertTrue(extension_hypothesis({"ema_gap_5m_atr":1})["eligible"])
        self.assertFalse(extension_hypothesis({"ema_gap_5m_atr":1.01})["eligible"])
        self.assertIsNone(extension_hypothesis({})["eligible"])
    def test_disagreement_does_not_change_rest(self):
        update={"status":"ERRO"}
        result=ws_comparison(self.row,update,self.samples,self.now)
        self.assertEqual(result["ws_status"],"ACERTO")
        self.assertFalse(result["agree"])
        self.assertFalse(result["broker_verified"])
        self.assertEqual(update,{"status":"ERRO"})
    def test_missing_late_and_conflicting_ticks(self):
        for samples in (self.samples[:1], [self.samples[0],dict(self.samples[1],receive_lag_seconds=20)],
                        self.samples+[dict(self.samples[1],price="1.1")],
                        [self.samples[0],dict(self.samples[1],timestamp="2026-12-03T12:01:01Z")]):
            self.assertEqual(ws_comparison(self.row,{"status":"ACERTO"},samples,self.now)["state"],"unavailable")
    def test_future_receipt_not_used(self):
        now=datetime(2026,12,3,12,1,1,tzinfo=timezone.utc)
        self.assertEqual(ws_comparison(self.row,{"status":"ACERTO"},self.samples,now)["state"],"unavailable")

    def test_price_sensitivity_preserves_result_and_exact_margin(self):
        from quality_audit import price_sensitivity
        update={"status":"ERRO","entry_price":"1.10000","final_price":"1.10005"}
        original=dict(update)
        ws=ws_comparison(self.row,update,self.samples,self.now)
        result=price_sensitivity(self.row,update,ws)
        self.assertEqual(Decimal(result["rest_signed_pips"]),Decimal("-0.5"))
        self.assertTrue(result["within_half_pip"])
        self.assertTrue(result["within_one_pip"])
        self.assertEqual(Decimal(result["final_abs_diff_pips"]),Decimal("1"))
        self.assertEqual(Decimal(result["signed_move_difference_pips"]),Decimal("1"))
        self.assertFalse(result["broker_verified"])
        self.assertEqual(update,original)

    def test_price_sensitivity_without_ws_or_with_bad_prices(self):
        from quality_audit import price_sensitivity
        r=price_sensitivity(self.row,{"entry_price":"1.10000","final_price":"1.10011"})
        self.assertFalse(r["within_one_pip"])
        self.assertEqual(r["transport_comparison"],"unavailable")
        self.assertEqual(price_sensitivity(self.row,{"entry_price":"nan","final_price":1})["state"],"unavailable")
