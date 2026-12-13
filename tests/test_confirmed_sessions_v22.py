import unittest
from iq_digital_sessions import load_schedule, market_status, can_schedule, forex_session_status, can_schedule_forex, due_events
from session_fixture_dec04 import SCHEDULE, FOREX_SCHEDULE
from iq_digital_sessions import load_forex_schedule
from unittest.mock import patch

class ConfirmedSessionTests(unittest.TestCase):
    def setUp(self):
        self.cal=load_schedule(SCHEDULE)
        guard=patch('iq_digital_sessions.load_forex_schedule',return_value=load_forex_schedule(FOREX_SCHEDULE))
        guard.start()
        self.addCleanup(guard.stop)
        self.assertIsNotNone(self.cal)
    def test_friday(self):
        for fn in (can_schedule,can_schedule_forex):
            self.assertTrue(fn("2026-12-04T08:16:00-03:00",calendar=self.cal))
        self.assertFalse(can_schedule("2026-12-04T16:24:00-03:00",calendar=self.cal))
        self.assertFalse(can_schedule("2026-12-04T16:30:00-03:00",calendar=self.cal))
        self.assertTrue(can_schedule_forex("2026-12-04T17:00:00-03:00",calendar=self.cal))
        self.assertFalse(can_schedule_forex("2026-12-04T18:54:00-03:00",calendar=self.cal))
        self.assertFalse(can_schedule_forex("2026-12-04T19:00:00-03:00",calendar=self.cal))
    def test_sunday_reopens_only_at_digital_open(self):
        self.assertFalse(can_schedule_forex("2026-12-06T22:59:00-03:00",calendar=self.cal))
        self.assertTrue(can_schedule("2026-12-06T23:00:00-03:00",calendar=self.cal))
        self.assertTrue(can_schedule_forex("2026-12-06T23:00:00-03:00",calendar=self.cal))
    def test_midnight_and_intraday_pause(self):
        self.assertFalse(can_schedule_forex("2026-12-06T23:54:00-03:00",calendar=self.cal))
        self.assertTrue(can_schedule("2026-12-07T00:00:00-03:00",calendar=self.cal))
        self.assertTrue(can_schedule_forex("2026-12-07T00:00:00-03:00",calendar=self.cal))
        self.assertFalse(can_schedule("2026-12-07T18:00:00-03:00",calendar=self.cal))
        self.assertTrue(can_schedule_forex("2026-12-07T18:00:00-03:00",calendar=self.cal))
    def test_closed_and_expired(self):
        for ts in ("2026-12-05T08:00:00-03:00","2026-12-10T08:00:00-03:00","2026-12-11T08:00:00-03:00"):
            self.assertFalse(can_schedule(ts,calendar=self.cal))
            self.assertFalse(can_schedule_forex(ts,calendar=self.cal))
    def test_recovery_of_opening_notice(self):
        self.assertEqual([e[0] for e in due_events("2026-12-04T08:16:00-03:00",self.cal)],["open"])
        self.assertEqual([e[0] for e in due_events("2026-12-04T16:31:00-03:00",self.cal)],["close"])
