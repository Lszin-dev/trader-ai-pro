import unittest
from unittest.mock import patch
from iq_digital_sessions import load_schedule
from session_fixture_dec04 import SCHEDULE
import pandas as pd
from expiry_lab import independent_rows

class IndependentHorizonTests(unittest.TestCase):
    def setUp(self):
        cal=load_schedule(SCHEDULE)
        self.assertIsNotNone(cal)
        guard=patch("iq_digital_sessions.load_schedule",return_value=cal)
        guard.start()
        self.addCleanup(guard.stop)
        self.now=pd.Timestamp("2026-12-07T15:00:05Z")
        self.frame=pd.DataFrame({"close":[1.1]*40},index=pd.date_range(end="2026-12-07T14:59:00Z",periods=40,freq="min"))
        self.quote={"valid":True,"provider":"twelvedata","transport":"websocket","cached":False,"price":1.10001,"quote_timestamp":"2026-12-07T15:00:02Z"}
        self.detail={"score":60,"checks":dict.fromkeys(("ema_1m","macd_1m","price_1m","rsi_1m","momentum_1m","candle_1m","trend_5m_consistent","ema_5m","macd_5m","price_5m"),True),
                     "metrics":{"trend_consistency_5m":100,"ema_gap_5m_atr":0.4,"atr_pct_1m":0.02}}
        self.states={}
    def run_rows(self,now=None,frame=None,quote=None):
        return independent_rows("FOREX:EURUSD",self.frame if frame is None else frame,{"CALL":self.detail},self.quote if quote is None else quote,self.now if now is None else now,self.states)
    def prime(self):
        self.assertEqual(self.run_rows(self.now-pd.Timedelta(minutes=1),self.frame.iloc[:-1],{}),[])
    def test_independent_m1(self):
        self.detail["checks"]["ema_5m"]=False
        self.prime()
        rows=self.run_rows()
        self.assertEqual([r["expiration_minutes"] for r in rows],[1])
        self.assertEqual(rows[0]["strategy_version"],"lab-independent-m1-v1")
    def test_independent_m5(self):
        self.detail["checks"]["candle_1m"]=False
        self.prime()
        self.assertEqual([r["expiration_minutes"] for r in self.run_rows()],[5])
    def test_same_candle_not_two(self):
        self.assertEqual(self.run_rows(),[])
        self.assertEqual(self.run_rows(),[])
    def test_stale_quote_blocks_both(self):
        self.prime()
        self.assertEqual(self.run_rows(quote=dict(self.quote,quote_timestamp="2026-12-07T14:59:00Z")),[])
    def test_adverse_quote_blocks(self):
        self.prime()
        self.assertEqual(self.run_rows(quote=dict(self.quote,price=1.09999)),[])
    def test_both_independent(self):
        self.prime()
        self.assertEqual([r["expiration_minutes"] for r in self.run_rows()],[1,5])
    def test_closed_session(self):
        self.assertEqual(self.run_rows(now=pd.Timestamp("2026-12-06T15:00:05Z")),[])
