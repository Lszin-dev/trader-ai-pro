"""Health guard and offline monitor integration tests."""
import unittest
from iq_mcp_health import ProductHealthGuard
from iq_mcp_feed import IQMarketDataError
from iq_mcp_client import ScriptedTransport
from iq_mcp_monitor import OfflineMarketMonitor
from test_iq_mcp_client import setup_replies, structured
from test_iq_mcp_monitor import listing, pair
from test_iq_mcp_feed import NOW


class HealthTests(unittest.TestCase):
    def setUp(self):
        self.t=0
        self.guard=ProductHealthGuard(clock=lambda:self.t)

    def test_three_failures_block_only_affected_product(self):
        for _ in range(3):
            self.guard.record("digital","FAILURE")
        self.assertFalse(self.guard.allow("digital"))
        self.assertTrue(self.guard.allow("forex"))
        self.assertEqual(self.guard.state("digital").failures,3)

    def test_success_resets_streak(self):
        self.guard.record("digital","FAILURE")
        self.guard.record("digital","SUCCESS")
        self.assertEqual(self.guard.state("digital").failures,0)

    def test_recovery_probe_success(self):
        for _ in range(3):
            self.guard.record("digital","FAILURE")
        self.t=60
        self.assertTrue(self.guard.allow("digital"))
        self.guard.record("digital","SUCCESS")
        self.assertIsNone(self.guard.state("digital").retry_at)

    def test_recovery_probe_failure(self):
        for _ in range(3):
            self.guard.record("digital","FAILURE")
        self.t=60
        self.guard.record("digital","FAILURE")
        self.assertFalse(self.guard.allow("digital"))
        self.assertEqual(self.guard.state("digital").retry_at,120)

    def test_neutral_not_failure(self):
        self.guard.record("digital","NEUTRAL")
        self.assertEqual(self.guard.state("digital").failures,0)

    def test_neutral_during_recovery_does_not_unlock(self):
        for _ in range(3):
            self.guard.record("digital","FAILURE")
        self.t=60
        self.guard.record("digital","NEUTRAL")
        self.assertFalse(self.guard.allow("digital"))

    def test_backwards_clock_rejected(self):
        self.guard.allow("digital")
        self.t=-1
        with self.assertRaises(IQMarketDataError):
            self.guard.allow("digital")

    def test_monitor_cooldown_no_reads(self):
        d=ScriptedTransport(setup_replies()+[TimeoutError("private")])
        m=OfflineMarketMonitor({"digital":d},health=self.guard)
        m.connect()
        for _ in range(3):
            m.scan(now=NOW)
        before=len(d.requests)
        report=m.scan(now=NOW)
        self.assertTrue(all(r.status=="HEALTH_COOLDOWN" for r in report.results))
        self.assertEqual(len(d.requests),before)

    def test_fault_discards_other_pair_same_product(self):
        data=listing()
        d=ScriptedTransport(setup_replies()+[structured(3,data)]+pair(4,data)+
                            [structured(8,data),TimeoutError("private")])
        m=OfflineMarketMonitor({"digital":d},health=self.guard)
        m.connect()
        report=m.scan(now=NOW)
        self.assertEqual([r.status for r in report.results],
                         ["PRODUCT_CYCLE_INVALID","DATA_UNAVAILABLE"])
        self.assertTrue(all(r.m1 is None and r.m5 is None for r in report.results))

    def test_cooldown_independent_of_other_product(self):
        for _ in range(3):
            self.guard.record("digital","FAILURE")
        data=listing(forex=True)
        d=ScriptedTransport(setup_replies())
        f=ScriptedTransport(setup_replies()+[structured(3,data)]+pair(4,data))
        m=OfflineMarketMonitor({"digital":d,"forex":f},health=self.guard)
        m.connect()
        report=m.scan(now=NOW)
        self.assertEqual([r.status for r in report.results],
                         ["HEALTH_COOLDOWN","HEALTH_COOLDOWN","PAIR_VALIDATED"])
        self.assertEqual(len(d.requests),3)


if __name__=="__main__":
    unittest.main()
