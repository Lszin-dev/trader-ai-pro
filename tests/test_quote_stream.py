import unittest
from datetime import datetime, timezone, timedelta
from quote_stream import QuoteStream

class QuoteStreamTests(unittest.TestCase):
    def setUp(self):
        self.stream=QuoteStream("test","EUR/USD")
        self.now=datetime(2026,11,30,22,0,tzinfo=timezone.utc)

    def test_fresh_then_expired(self):
        self.assertTrue(self.stream.ingest({"event":"price","symbol":"EUR/USD","price":1.09,"timestamp":self.now.timestamp()},self.now))
        self.assertEqual(self.stream.current(self.now)["transport"],"websocket")
        self.assertIsNone(self.stream.current(self.now+timedelta(seconds=16)))

    def test_stale_does_not_become_fresh_by_receipt(self):
        self.stream.ingest({"event":"price","symbol":"EUR/USD","price":1.09,"timestamp":(self.now-timedelta(seconds=111)).timestamp()},self.now)
        self.assertIsNone(self.stream.current(self.now))
        self.assertEqual(self.stream.snapshot(self.now)["receive_lag_seconds"],111)

    def test_invalid_wrong_symbol_and_disconnect(self):
        self.assertFalse(self.stream.ingest({"event":"price","symbol":"GBP/USD","price":1.09,"timestamp":self.now.timestamp()},self.now))
        self.assertFalse(self.stream.ingest({"event":"price","symbol":"EUR/USD","price":"nan","timestamp":self.now.timestamp()},self.now))
        self.assertFalse(self.stream.ingest({"event":"price","symbol":"EUR/USD","price":1.09,"timestamp":(self.now+timedelta(seconds=5)).timestamp()},self.now))
        self.stream.ingest({"event":"price","symbol":"EUR/USD","price":1.09,"timestamp":self.now.timestamp()},self.now)
        self.stream._status("disconnected",True)
        self.assertIsNone(self.stream.current(self.now))
