"""Offline boundary checks for the 24 December screenshots."""
import unittest
from unittest.mock import patch
import m1_demo as demo
from iq_digital_sessions import (load_schedule, load_forex_schedule, stamp,
    market_status, forex_session_status, can_schedule, can_schedule_forex, due_events)
from sessions_config import SCHEDULE, FOREX_SCHEDULE


def at(day, hm):
    return stamp(f"2026-12-{day}T{hm}:00-03:00")


class Holiday(unittest.TestCase):
    def setUp(self):
        self.d = load_schedule(SCHEDULE)
        self.f = load_forex_schedule(FOREX_SCHEDULE)
        self.assertIsNotNone(self.d)
        self.assertIsNotNone(self.f)

    def check(self, day, hm, digital, forex):
        t = at(day, hm)
        self.assertEqual(market_status(t, self.d)["open"], digital)
        self.assertEqual(forex_session_status(t, self.d, self.f)["open"], forex)

    def test_eve(self):
        self.check(24, "16:29", True, True)
        self.check(24, "16:30", False, True)
        self.check(24, "19:00", False, False)
        self.check(24, "23:00", False, False)
        self.assertFalse(due_events(at(24,"22:55"),self.d))

    def test_closures(self):
        for day in (25, 26):
            for hour in range(24):
                self.check(day, f"{hour:02}:00", False, False)
        self.assertFalse(any(a < at(27,"00:00") and b > at(25,"00:00")
                             for cal in (self.d,self.f) for a,b in cal[2]))

    def test_sunday(self):
        self.assertIn((at(27,"19:01"),at(27,"23:59")), self.f[2])
        self.check(27,"19:01",False,False)
        self.check(27,"22:59",False,False)
        self.check(27,"23:00",True,True)
        self.check(27,"23:59",False,False)

    def test_weekdays(self):
        for day in (28,29,30):
            self.check(day,"00:00",True,True)
            self.check(day,"16:30",False,True)
            self.check(day,"23:00",True,True)
            self.check(day,"23:59",False,False)

    def test_no_expiry_on_boundary(self):
        for expiry, minute in ((1,29),(5,25)):
            self.assertFalse(can_schedule(at(24,"16:20"),at(24,f"16:{minute}"),expiry,self.d))
            self.assertFalse(can_schedule_forex(at(24,"18:50"),at(24,f"18:{minute+30}"),expiry,self.d,self.f))

    def test_hard_stop_and_badge(self):
        end = at(31,"00:00")
        self.assertEqual(self.d[1],end)
        self.assertEqual(self.f[1],end)
        self.assertEqual(demo.STOP,end)
        self.assertEqual(demo.BADGE_END,at(27,"00:00"))
        with patch.object(demo,"armed",return_value=True):
            self.assertTrue(demo.active(at(30,"23:00")))
            self.assertFalse(demo.active(end))
        self.assertEqual(market_status(end,self.d)["state"],"unknown")
        self.assertEqual(forex_session_status(end,self.d,self.f)["state"],"unknown")
