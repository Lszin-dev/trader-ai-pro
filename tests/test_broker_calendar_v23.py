import unittest
from iq_digital_sessions import (load_schedule,load_forex_schedule,can_schedule,
    can_schedule_forex,forex_session_status,daily_close_due)
from session_fixture_dec04 import SCHEDULE,FOREX_SCHEDULE
from datetime import datetime

class BrokerCalendarTests(unittest.TestCase):
    def setUp(self):
        self.d=load_schedule(SCHEDULE)
        self.f=load_forex_schedule(FOREX_SCHEDULE)
        self.assertIsNotNone(self.d)
        self.assertIsNotNone(self.f)
    def fx(self,t):
        return can_schedule_forex(t,calendar=self.d,forex_calendar=self.f)
    def close(self,t):
        return daily_close_due(t,self.d,self.f)
    def test_friday(self):
        self.assertTrue(self.fx("2026-12-04T08:21:00-03:00"))
        self.assertFalse(can_schedule("2026-12-04T16:30:00-03:00",calendar=self.d))
        self.assertTrue(self.fx("2026-12-04T17:00:00-03:00"))
        self.assertFalse(self.fx("2026-12-04T18:54:00-03:00"))
        self.assertEqual(self.close("2026-12-04T19:00:00-03:00"),datetime.fromisoformat("2026-12-04T19:00:00-03:00"))
    def test_sunday(self):
        self.assertFalse(self.fx("2026-12-06T19:01:00-03:00"))
        self.assertFalse(self.fx("2026-12-06T22:59:00-03:00"))
        self.assertTrue(self.fx("2026-12-06T23:00:00-03:00"))
        self.assertFalse(self.fx("2026-12-06T23:53:00-03:00"))
    def test_weekday_pause_and_end(self):
        self.assertTrue(self.fx("2026-12-07T00:00:00-03:00"))
        self.assertTrue(self.fx("2026-12-07T18:00:00-03:00"))
        self.assertFalse(self.fx("2026-12-07T23:59:00-03:00"))
        self.assertEqual(self.close("2026-12-07T23:59:00-03:00"),datetime.fromisoformat("2026-12-07T23:59:00-03:00"))
    def test_closed_and_expired(self):
        for t in ("2026-12-05T09:00:00-03:00","2026-12-10T09:00:00-03:00","2026-12-11T09:00:00-03:00"):
            self.assertFalse(self.fx(t))
            self.assertIsNone(self.close(t))
    def test_invalid_forex_instrument(self):
        self.assertIsNone(load_forex_schedule(SCHEDULE))
