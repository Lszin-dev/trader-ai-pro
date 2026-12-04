import unittest
from datetime import datetime,timezone,timedelta
from iq_digital_sessions import load_schedule,market_status,can_schedule,due_events
from telegram_market import closing_message,preparation_message,DAILY_PREPARATION

class SessionTests(unittest.TestCase):
    def setUp(self):
        self.cal=load_schedule({"instrument":"EURUSD-op Digital","valid_from":"2026-12-03T00:00:00-03:00","valid_until":"2026-12-05T00:00:00-03:00","windows":[["2026-12-03T22:00:00-03:00","2026-12-04T15:30:00-03:00"]]})
    def test_closed_before_open(self):
        self.assertFalse(can_schedule("2026-12-03T21:59:00-03:00",calendar=self.cal))
        self.assertEqual(due_events("2026-12-03T21:55:00-03:00",self.cal)[0][0],"preopen")
    def test_open_and_cutoff(self):
        self.assertTrue(can_schedule("2026-12-03T22:00:00-03:00",calendar=self.cal))
        self.assertTrue(can_schedule("2026-12-04T15:23:59-03:00",calendar=self.cal))
        self.assertFalse(can_schedule("2026-12-04T15:24:00-03:00",calendar=self.cal))
        self.assertFalse(can_schedule("2026-12-04T15:30:00-03:00",calendar=self.cal))
    def test_expired_calendar_and_exact_instrument(self):
        self.assertEqual(market_status("2026-12-05T00:00:00-03:00",self.cal)["state"],"unknown")
        self.assertIsNone(load_schedule({"instrument":"EURUSD OTC"}))
    def test_close_event(self):
        self.assertEqual(due_events("2026-12-04T15:31:00-03:00",self.cal)[0][0],"close")
        self.assertEqual(due_events("2026-12-04T16:01:00-03:00",self.cal),[])
    def test_close_report_deduplicates(self):
        a,b=self.cal[2][0]
        r={"provider":"twelvedata","ativo":"FOREX:EURUSD","direction":"CALL","entry_at":"2026-12-03T22:01:00-03:00","expiration_minutes":1,"status":"ACERTO"}
        msg=closing_message(a,b,[r,r])
        self.assertIn("1 GREEN",msg)
        self.assertIn("IQ Option não verificada",msg)

    def test_daily_preparation_rotation(self):
        start=datetime(2026,12,4,12,tzinfo=timezone.utc)
        messages=[preparation_message(start+timedelta(days=i)) for i in range(len(DAILY_PREPARATION))]
        phrases=[message.splitlines()[2] for message in messages]
        self.assertEqual(len(set(phrases)),len(DAILY_PREPARATION))
        self.assertEqual(preparation_message(start),preparation_message(start))
        self.assertTrue(all("Pesquisa/demo" in message for message in messages))
