import unittest
from datetime import datetime,timedelta,timezone
from iq_session_research_gate import reconcile_session

class SessionResearchGateTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,10,15,33,tzinfo=timezone.utc)
        self.rows=[{"id":1861,"name":"EUR/USD","is_open":True}]
    def status(self,**kwargs):
        args={"now":self.now,"observed_at":self.now,"started_at":self.now-timedelta(seconds=1),"assets":self.rows}
        args.update(kwargs)
        result=reconcile_session(**args)
        for flag in ("signals_enabled","publication_enabled","broker_settlement_verified","expiry_window_verified"):
            self.assertIs(result[flag],False)
        return result
    def test_open_calendar_conflict_research_only(self):
        r=self.status()
        self.assertTrue(r["research_allowed"])
        self.assertTrue(r["schedule_conflict"])
        self.assertEqual(r["scheduled_state"],"scheduled_closed")
    def test_closed_overrides_calendar_for_research(self):
        now=datetime(2026,12,9,15,33,tzinfo=timezone.utc)
        r=self.status(now=now,observed_at=now,started_at=now,assets=[dict(self.rows[0],is_open=False)])
        self.assertFalse(r["research_allowed"])
        self.assertTrue(r["schedule_conflict"])
    def test_missing_market(self):
        self.assertEqual(self.status(assets=[{"id":76,"name":"EUR/USD (OTC)","is_open":True}])["state"],"UNKNOWN")
    def test_duplicate_identity(self):
        self.assertFalse(self.status(assets=self.rows*2)["research_allowed"])
    def test_wrong_identity(self):
        self.assertFalse(self.status(assets=[dict(self.rows[0],id=76)])["research_allowed"])
    def test_conflicting_id_fields(self):
        self.assertFalse(self.status(assets=[dict(self.rows[0],asset_id=1861,id=76)])["research_allowed"])
    def test_unknown_availability(self):
        self.assertFalse(self.status(assets=[dict(self.rows[0],is_open="true")])["research_allowed"])
    def test_stale_observation(self):
        old=self.now-timedelta(seconds=46)
        self.assertFalse(self.status(observed_at=old,started_at=old)["research_allowed"])
    def test_future_observation(self):
        self.assertFalse(self.status(observed_at=self.now+timedelta(seconds=1))["research_allowed"])
    def test_slow_read(self):
        self.assertFalse(self.status(started_at=self.now-timedelta(seconds=16))["research_allowed"])
    def test_midnight_stop(self):
        now=datetime(2026,12,11,2,55,tzinfo=timezone.utc)
        r=self.status(now=now,observed_at=now,started_at=now)
        self.assertFalse(r["research_allowed"])
        self.assertEqual(r["reason"],"MIDNIGHT_GUARD")
    def test_expired_calendar_does_not_fake_expiry(self):
        now=datetime(2026,12,11,15,33,tzinfo=timezone.utc)
        r=self.status(now=now,observed_at=now,started_at=now)
        self.assertTrue(r["research_allowed"])
        self.assertEqual(r["scheduled_state"],"unknown")
