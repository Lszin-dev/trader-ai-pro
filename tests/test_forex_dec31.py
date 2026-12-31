"""Current week only, never infer Digital hours from Forex."""
import unittest
from iq_digital_sessions import load_forex_schedule, forex_session_status, stamp
from forex_dec31_candidate import FOREX_SCHEDULE


class YearEnd(unittest.TestCase):
    def setUp(self):
        self.fx = load_forex_schedule(FOREX_SCHEDULE)
        self.assertIsNotNone(self.fx)

    def test_holiday_bounds(self):
        a,b,windows = self.fx
        self.assertEqual(a,stamp("2026-12-31T00:00:00-03:00"))
        self.assertEqual(b,stamp("2027-01-04T00:00:00-03:00"))
        self.assertEqual(list(windows), [
            (a,stamp("2026-12-31T19:00:00-03:00")),
            (stamp("2027-01-03T19:01:00-03:00"),stamp("2027-01-03T23:59:00-03:00"))])

    def test_expired_digital_never_unlocks_forex(self):
        a,b,windows = self.fx
        expired = (stamp("2026-12-24T00:00:00-03:00"),a,[])
        for start,end in windows:
            state = forex_session_status(start,expired,self.fx)
            self.assertFalse(state["open"])
            self.assertEqual(state["state"],"unknown")
