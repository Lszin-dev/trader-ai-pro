import unittest
from compare_broker_ticks import compare

class BrokerTickTests(unittest.TestCase):
    def setUp(self):
        self.row={"signal_reference":"test","expiration_minutes":"1","broker_instrument":"EURUSD-op Digital",
                  "opened_at":"2026-12-03T15:51:00.033Z","closed_at":"2026-12-03T15:52:00Z",
                  "strike":"1.082505","broker_close":"1.082275","broker_result":"ERRO","direction":"CALL"}
    def tick(self,t,p):
        return {"instrument":"candidate","timestamp":t,"price":p}
    def run_compare(self,ticks,rows=None):
        return compare([self.row] if rows is None else rows,ticks,"test source","candidate")
    def test_agreement_uses_actual_strike(self):
        result=self.run_compare([self.tick("2026-12-03T15:52:00Z","1.082275")])
        self.assertEqual(result["agreement_pct"],100)
        self.assertEqual(result["median_settlement_error_pips"],"0.000000")
    def test_mismatch(self):
        result=self.run_compare([self.tick("2026-12-03T15:52:00Z","1.08258")])
        self.assertEqual(result["counts"]["different"],1)
        self.assertEqual(result["agreement_pct"],0)
    def test_stale_or_future_not_substituted(self):
        result=self.run_compare([self.tick("2026-12-03T15:51:58Z","1.082275"),self.tick("2026-12-03T15:52:00.001Z","1.082275")])
        self.assertEqual(result["compared"],0)
        self.assertIsNone(result["agreement_pct"])
    def test_reject_duplicates(self):
        with self.assertRaises(ValueError):
            self.run_compare([], [self.row,self.row])
        with self.assertRaises(ValueError):
            self.run_compare([self.tick("2026-12-03T15:52:00Z","1.082275"),self.tick("2026-12-03T15:52:00Z","1.08258")])
