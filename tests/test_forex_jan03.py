import unittest
from datetime import timedelta
from forex_jan03_candidate import FOREX_SCHEDULE
from iq_digital_sessions import (load_forex_schedule, load_schedule, stamp,
                                 forex_session_status, can_schedule_forex)


class Sunday(unittest.TestCase):
    def setUp(self):
        self.fx = load_forex_schedule(FOREX_SCHEDULE)
        self.start = stamp("2027-01-03T22:01:00Z")
        self.end = stamp("2027-01-04T02:59:00Z")
        # Synthetic Digital fixtures only, no assumption about real availability.
        self.synthetic = (self.fx[0], self.fx[1], [(self.start,self.end)])

    def test_countdown(self):
        predicted = stamp("2027-01-01T15:12:46-03:00")+timedelta(days=2,hours=3,minutes=48,seconds=15)
        self.assertEqual(predicted.replace(second=0),self.start)
        self.assertEqual(self.fx[2],[(self.start,self.end)])
        self.assertIsNone(load_schedule(FOREX_SCHEDULE))

    def test_no_digital_no_forex(self):
        for digital in ((self.fx[0],self.fx[1],[]),(self.fx[0],self.start,[])):
            self.assertFalse(forex_session_status(self.start,digital,self.fx)["open"])
            self.assertFalse(can_schedule_forex(self.start,calendar=digital,forex_calendar=self.fx))

    def test_wait_for_later_digital(self):
        later = self.start+timedelta(hours=1)
        digital = (self.fx[0],self.fx[1],[(later,self.end)])
        self.assertFalse(forex_session_status(self.start,digital,self.fx)["open"])
        self.assertTrue(forex_session_status(later,digital,self.fx)["open"])

    def test_exclusive_end_and_expiry(self):
        self.assertFalse(forex_session_status(self.end,self.synthetic,self.fx)["open"])
        for minutes in (1,5):
            entry = self.end-timedelta(minutes=minutes)
            self.assertFalse(can_schedule_forex(self.start,entry,minutes,self.synthetic,self.fx))
            self.assertTrue(can_schedule_forex(self.start,entry-timedelta(minutes=1),minutes,self.synthetic,self.fx))

    def test_monday_unknown(self):
        monday=stamp("2027-01-04T00:00:00-03:00")
        self.assertEqual(self.fx[1],monday)
        self.assertEqual(forex_session_status(monday,self.synthetic,self.fx)["state"],"unknown")
