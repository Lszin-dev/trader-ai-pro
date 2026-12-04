import unittest
from decimal import Decimal
import pandas as pd
from forex_paper import net_pips,evaluate_position,daily_forex_message
from datetime import date

class ForexPaperTests(unittest.TestCase):
    def setUp(self):
        self.entry=pd.Timestamp("2026-12-04T12:00:00Z")
        self.row={"status":"PENDENTE","side":"COMPRA","entry_at":self.entry.isoformat(),
                  "max_exit_at":(self.entry+pd.Timedelta(minutes=5)).isoformat(),"spread_pips":"0.7","target_pips":"1.5","stop_pips":"1.0"}
    def frame(self,opens):
        return pd.DataFrame({"open":opens,"close":opens,"high":[x+0.00001 for x in opens],"low":[x-0.00001 for x in opens]},
                             index=pd.date_range(self.entry,periods=len(opens),freq="min"))
    def test_direction_and_spread(self):
        self.assertEqual(net_pips("COMPRA","1.1","1.10005","0.7"),Decimal("-0.2"))
        self.assertEqual(net_pips("VENDA","1.1","1.0999","0.7"),Decimal("0.3"))
    def test_first_exit_not_best_future(self):
        frame=self.frame([1.1,1.10025,1.101,1.1003,1.1004,1.1005])
        result=evaluate_position(self.row,frame,self.entry+pd.Timedelta(minutes=6))
        self.assertEqual(result["exit_reason"],"OBJETIVO")
        self.assertEqual(pd.Timestamp(result["exit_at"]),self.entry+pd.Timedelta(minutes=1))
        self.assertEqual(Decimal(result["net_pips"]),Decimal("1.8"))
    def test_stop_with_cost(self):
        result=evaluate_position(self.row,self.frame([1.1,1.09995]),self.entry+pd.Timedelta(minutes=2))
        self.assertEqual(result["exit_reason"],"LIMITE")
        self.assertEqual(result["status"],"ERRO")
    def test_missing_bar_not_skipped(self):
        frame=self.frame([1.1,1.1001,1.101,1.1003,1.1004,1.1005]).drop(self.entry+pd.Timedelta(minutes=1))
        self.assertIsNone(evaluate_position(self.row,frame,self.entry+pd.Timedelta(minutes=6)))
        self.assertEqual(evaluate_position(self.row,frame,self.entry+pd.Timedelta(minutes=21))["status"],"SEM_DADOS")
    def test_report_no_data(self):
        self.assertIn("N/D",daily_forex_message(date(2026,12,4),[]))
