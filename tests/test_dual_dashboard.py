import unittest
from collections import Counter
import pandas as pd
from dual_dashboard import session_gate,count_status,rate

class DualDashboardTests(unittest.TestCase):
    def setUp(self):
        self.now=pd.Timestamp("2026-12-03T22:00:00-03:00")
        self.row={"atualizado_em":self.now.isoformat(),"status":"observed","detalhes":{"new_signals_allowed":True,
            "digital_session":{"state":"scheduled_open","open":True,"start":"2026-12-03T21:00:00-03:00","end":"2026-12-04T00:00:00-03:00"}}}
        self.worker={"atualizado_em":self.now.isoformat(),"status":"observed"}
    def test_open_with_current_state(self):
        self.assertTrue(session_gate(self.row,self.worker,self.now)[0])
    def test_missing_calendar_and_stale_fail_closed(self):
        self.assertFalse(session_gate(dict(self.row,detalhes={}),self.worker,self.now)[0])
        self.assertFalse(session_gate(self.row,self.worker,self.now+pd.Timedelta(minutes=6))[0])
    def test_forex_open_does_not_override_digital_closed(self):
        self.row["detalhes"]["digital_session"]["open"]=False
        self.worker["detalhes"]={"market":{"open":True}}
        self.assertFalse(session_gate(self.row,self.worker,self.now)[0])
    def test_expiry_cutoff(self):
        self.row["detalhes"]["digital_session"]["end"]=(self.now+pd.Timedelta(minutes=6)).isoformat()
        self.assertFalse(session_gate(self.row,self.worker,self.now)[0])
    def test_denominator(self):
        c=count_status([{"status":"ACERTO","n":2},{"status":"ERRO","n":3},{"status":"EMPATE","n":5},{"status":"PENDENTE","n":1}])
        self.assertEqual(rate(c),40)
        self.assertIsNone(rate(Counter()))
