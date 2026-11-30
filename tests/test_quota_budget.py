import unittest
from datetime import datetime, timezone, timedelta
from quota_budget import DailyBudget, adaptive_scan_interval

class BudgetTests(unittest.TestCase):
    def test_daily_budget_and_rollover(self):
        now=datetime(2026,11,30,23,59,tzinfo=timezone.utc)
        b=DailyBudget(3)
        self.assertTrue(b.reserve(3,now))
        self.assertFalse(b.reserve(1,now))
        self.assertTrue(b.reserve(1,now+timedelta(minutes=1)))

    def test_provider_sync_never_reduces_local_count(self):
        b=DailyBudget(750)
        b.reserve(5)
        b.sync({"daily_usage":2,"plan_daily_limit":800})
        self.assertEqual(b.snapshot()["estimated_credits"],5)
        b.sync({"daily_usage":748,"plan_daily_limit":800})
        self.assertTrue(b.reserve())
        self.assertFalse(b.reserve())

    def test_lower_provider_limit(self):
        b=DailyBudget()
        b.sync({"daily_usage":0,"plan_daily_limit":100})
        self.assertEqual(b.snapshot()["budget_limit"],95)


class AdaptiveTests(unittest.TestCase):
    def test_fast_only_for_pending_candidate_with_headroom(self):
        now = datetime(2026,11,30,20,tzinfo=timezone.utc)
        snapshot = {'budget_limit':750,'estimated_credits':500}
        self.assertEqual(adaptive_scan_interval(snapshot,False,now),120)
        self.assertEqual(adaptive_scan_interval(snapshot,True,now),60)

    def test_tight_budget_paces_without_accelerating(self):
        now = datetime(2026,11,30,15,10,tzinfo=timezone.utc)
        snapshot = {'budget_limit':750,'estimated_credits':525}
        self.assertEqual(adaptive_scan_interval(snapshot,True,now),180)

    def test_exhaustion_does_not_increase_frequency(self):
        now = datetime(2026,11,30,20,tzinfo=timezone.utc)
        self.assertEqual(adaptive_scan_interval({'budget_limit':750,'estimated_credits':750},True,now),120)

    def test_maximum_pacing_keeps_heartbeat(self):
        now = datetime(2026,11,30,12,tzinfo=timezone.utc)
        self.assertEqual(adaptive_scan_interval({'budget_limit':750,'estimated_credits':680},True,now),240)
