import unittest
from datetime import datetime, timezone
from quota_budget import scan_budget_projection

class ProjectionTests(unittest.TestCase):
    def test_pressure(self):
        now=datetime(2026,12,16,12,tzinfo=timezone.utc)
        r=scan_budget_projection(dict(budget_limit=750,estimated_credits=680),now)
        self.assertTrue(r["separate_read_pacing_needed"])
        self.assertGreater(r["minimum_read_interval"],240)
    def test_exhaustion(self):
        r=scan_budget_projection(dict(budget_limit=750,estimated_credits=750))
        self.assertIsNone(r["minimum_read_interval"])
        self.assertEqual(r["available_scan_credits"],0)
    def test_headroom(self):
        now=datetime(2026,12,16,23,tzinfo=timezone.utc)
        r=scan_budget_projection(dict(budget_limit=750,estimated_credits=500),now)
        self.assertFalse(r["separate_read_pacing_needed"])
