"""Saved Digital tab, Jan 2 BRT. Schedule only, no live broker verification."""
import json
from pathlib import Path
from datetime import timedelta
import unittest
from forex_jan03_candidate import FOREX_SCHEDULE
from iq_digital_sessions import (load_schedule, load_forex_schedule, stamp,
    market_status, forex_session_status, can_schedule, due_events)


def at(day, hm):
    return stamp(f"2027-01-{day:02d}T{hm}:00-03:00")


class JanuaryDigital(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "digital_jan02_candidate.json"
        cls.digital = load_schedule(json.loads(path.read_text(encoding="utf-8")))
        cls.forex = load_forex_schedule(FOREX_SCHEDULE)

    def test_week(self):
        start, end, windows = self.digital
        self.assertEqual((start,end,len(windows)),(at(2,"00:00"),at(9,"00:00"),10))
        for i in range(7*1440):
            day = 2+i//1440
            minute = i%1440
            expected = (4<=day<=8 and minute<990) or (3<=day<=7 and 1380<=minute<1439)
            now = start+timedelta(minutes=i)
            self.assertEqual(market_status(now,self.digital)["open"],expected,now)

    def test_sunday(self):
        self.assertEqual(at(3,"23:00"),stamp("2027-01-04T02:00:00Z"))
        self.assertEqual(due_events(at(3,"22:50"),self.digital)[0][0],"preopen")
        self.assertFalse(market_status(at(3,"23:00"),self.digital)["broker_live_verified"])

    def test_forex_dependency(self):
        for time, expected in (("19:01",False),("22:59",False),("23:00",True),("23:59",False)):
            self.assertEqual(forex_session_status(at(3,time),self.digital,self.forex)["open"],expected)
        self.assertEqual(forex_session_status(at(4,"00:00"),self.digital,self.forex)["state"],"unknown")

    def test_no_expiry_at_close(self):
        for start, end in self.digital[2]:
            for expiry in (1,5):
                entry=end-timedelta(minutes=expiry)
                self.assertFalse(can_schedule(start,entry,expiry,self.digital))
                self.assertTrue(can_schedule(start,entry-timedelta(minutes=1),expiry,self.digital))

    def test_no_rollover(self):
        self.assertFalse(due_events(at(8,"22:55"),self.digital))
        self.assertEqual(market_status(at(9,"00:00"),self.digital)["state"],"unknown")
