"""Dated calendar regression, offline only."""
import unittest
from iq_digital_sessions import (load_schedule,load_forex_schedule,market_status,
    can_schedule,can_schedule_forex,forex_session_status,due_events)
from session_fixture_dec13 import SCHEDULE,FOREX_SCHEDULE
from digital_publication_guard import digital_publication_state


class WeeklyCalendarTests(unittest.TestCase):
    def setUp(self):
        self.d=load_schedule(SCHEDULE)
        self.f=load_forex_schedule(FOREX_SCHEDULE)
        self.assertIsNotNone(self.d)
        self.assertIsNotNone(self.f)

    def test_sunday_digital_and_forex_ambiguity(self):
        self.assertFalse(can_schedule("2026-12-13T22:59:00-03:00",calendar=self.d))
        self.assertTrue(can_schedule("2026-12-13T23:00:00-03:00",calendar=self.d))
        self.assertFalse(can_schedule_forex("2026-12-13T23:00:00-03:00",calendar=self.d,forex_calendar=self.f))

    def test_all_four_weekdays(self):
        for day in range(14,18):
            date=f"2026-12-{day}"
            for hour in ("00:00","12:00","23:00"):
                self.assertTrue(can_schedule(f"{date}T{hour}:00-03:00",calendar=self.d))
            self.assertFalse(can_schedule(f"{date}T16:30:00-03:00",calendar=self.d))
            self.assertTrue(can_schedule_forex(f"{date}T18:00:00-03:00",calendar=self.d,forex_calendar=self.f))
            self.assertFalse(can_schedule(f"{date}T16:24:00-03:00",calendar=self.d))

    def test_friday_and_weekend(self):
        self.assertTrue(can_schedule("2026-12-18T12:00:00-03:00",calendar=self.d))
        self.assertFalse(can_schedule("2026-12-18T23:00:00-03:00",calendar=self.d))
        self.assertTrue(can_schedule_forex("2026-12-18T18:00:00-03:00",calendar=self.d,forex_calendar=self.f))
        self.assertFalse(can_schedule_forex("2026-12-18T18:54:00-03:00",calendar=self.d,forex_calendar=self.f))
        self.assertFalse(can_schedule("2026-12-19T12:00:00-03:00",calendar=self.d))

    def test_expired_and_previous_week(self):
        for date in ("2026-12-12","2026-12-20","2026-12-21"):
            self.assertEqual(market_status(f"{date}T12:00:00-03:00",self.d)["state"],"unknown")
            self.assertEqual(forex_session_status(f"{date}T12:00:00-03:00",self.d,self.f)["state"],"unknown")

    def test_open_notice_and_midnight_cutoff(self):
        self.assertEqual([e[0] for e in due_events("2026-12-13T22:55:00-03:00",self.d)],["preopen"])
        self.assertFalse(can_schedule("2026-12-13T23:53:00-03:00",calendar=self.d))
        self.assertTrue(can_schedule("2026-12-14T00:00:00-03:00",calendar=self.d))

    def test_scheduled_does_not_verify_broker_or_enable_publication(self):
        self.assertFalse(market_status("2026-12-14T12:00:00-03:00",self.d)["broker_live_verified"])
        self.assertFalse(digital_publication_state({})["publication_enabled"])
        self.assertFalse(digital_publication_state({"DIGITAL_RESEARCH_ONLY":"true"})["publication_enabled"])

    def test_current_config_is_valid_and_bounded(self):
        import sessions_config as current
        for cal in (load_schedule(current.SCHEDULE),load_forex_schedule(current.FOREX_SCHEDULE)):
            self.assertIsNotNone(cal)
            start,end,windows=cal
            self.assertTrue(windows)
            self.assertTrue(all(start<=a<b<=end for a,b in windows))
        self.assertEqual(load_schedule(current.SCHEDULE)[:2],
                         load_forex_schedule(current.FOREX_SCHEDULE)[:2])
