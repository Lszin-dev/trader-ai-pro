import os
import unittest
from unittest.mock import patch
from datetime import timedelta
from calendar_health import describe, calendar_health
from iq_digital_sessions import load_schedule, stamp

class CalendarHealthTests(unittest.TestCase):
    def setUp(self):
        self.cal=load_schedule({"instrument":"EURUSD-op Digital",
            "valid_from":"2026-12-13T00:00:00-03:00",
            "valid_until":"2026-12-20T00:00:00-03:00",
            "windows":[["2026-12-18T00:00:00-03:00","2026-12-18T16:30:00-03:00"]]})
        self.assertIsNotNone(self.cal)

    def test_valid_and_renewal_boundary(self):
        end=self.cal[2][-1][1]
        self.assertEqual(describe(self.cal,end-timedelta(hours=48,seconds=1))["state"],"valid")
        result=describe(self.cal,end-timedelta(hours=48))
        self.assertEqual(result["state"],"renewal_due")
        self.assertTrue(result["renewal_due"])
        self.assertFalse(result["broker_live_verified"])

    def test_no_windows_then_expiry(self):
        self.assertEqual(describe(self.cal,self.cal[2][-1][1])["state"],"no_remaining_windows")
        self.assertEqual(describe(self.cal,self.cal[1])["state"],"expired")

    def test_future_empty_and_invalid(self):
        self.assertEqual(describe(self.cal,self.cal[0]-timedelta(seconds=1))["state"],"not_yet_valid")
        self.assertEqual(describe((self.cal[0],self.cal[1],[]),self.cal[0])["state"],"no_remaining_windows")
        self.assertTrue(describe(None,self.cal[0])["renewal_due"])

    def test_bad_override_never_falls_back(self):
        with patch.dict(os.environ,{"IQ_DIGITAL_SESSIONS_JSON":"invalid","IQ_FOREX_SESSIONS_JSON":"{}"}):
            result=calendar_health(self.cal[0])
        self.assertEqual(result["digital"]["state"],"invalid")
        self.assertEqual(result["forex"]["state"],"invalid")
        self.assertTrue(result["forex"]["renewal_due"])
