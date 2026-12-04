import unittest
from unittest.mock import patch
import pandas as pd
from forex_paper import candidate,REQUIRED

class ForexAuditTests(unittest.TestCase):
    def setUp(self):
        self.frame=pd.DataFrame({"close":[1.1]})
        self.now=pd.Timestamp("2026-12-04T13:00:00Z")
        self.diag={"score":90,"checks":dict.fromkeys(REQUIRED,True),
                   "metrics":{"atr_pct_1m":0.02,"ema_gap_5m_atr":0.5}}
    def test_missing_metrics(self):
        audit={}
        self.assertEqual(candidate(self.frame,{},self.now,audit=audit),("AGUARDAR",{}))
        self.assertEqual(audit["CALL"]["state"],"missing_metrics")
    def test_insufficient_volatility(self):
        d=dict(self.diag,metrics={"atr_pct_1m":0.001,"ema_gap_5m_atr":0.5})
        audit={}
        self.assertEqual(candidate(self.frame,{"PUT":d},self.now,audit=audit),("AGUARDAR",{}))
        self.assertEqual(audit["PUT"]["state"],"insufficient_atr")
    def test_technical_check(self):
        d=dict(self.diag,checks={})
        audit={}
        self.assertEqual(candidate(self.frame,{"CALL":d},self.now,audit=audit),("AGUARDAR",{}))
        self.assertEqual(audit["CALL"]["state"],"technical_checks")
        self.assertEqual(set(audit["CALL"]["failed_checks"]),set(REQUIRED))
    def test_eligible_and_audit_independent(self):
        guard={"state":"observed","eligible":True}
        with patch("forex_paper.reversal_features",return_value=guard):
            audit={}
            r=candidate(self.frame,{"CALL":self.diag},self.now,audit=audit)
            self.assertEqual(r,candidate(self.frame,{"CALL":self.diag},self.now))
            self.assertEqual(r[0],"CALL")
            self.assertEqual(audit["CALL"]["state"],"eligible")
    def test_reversal_rejection(self):
        with patch("forex_paper.reversal_features",return_value={"state":"observed","eligible":False}):
            audit={}
            self.assertEqual(candidate(self.frame,{"CALL":self.diag},self.now,audit=audit),("AGUARDAR",{}))
            self.assertEqual(audit["CALL"]["state"],"reversal_filter")
