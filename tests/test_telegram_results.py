import unittest
from datetime import datetime,timezone,date
from unittest.mock import Mock,patch
from telegram_results import result_messages,daily_message
from telegram_alerts import notify_group_events

class ResultTests(unittest.TestCase):
    def setUp(self):
        self.obs="2026-12-02T12:00:05+00:00"
        self.entry="2026-12-02T12:01:00+00:00"
        self.receipt={"reference":"example","asset":"FOREX:EURUSD","direction":"CALL","entry":self.entry,"members":[["conservador",self.obs]]}
        self.row={"provider":"twelvedata","ativo":"FOREX:EURUSD","direction":"CALL","entry_at":self.entry,
                  "observed_at":self.obs,"strategy_version":"technical-v2.1","expiration_minutes":1,
                  "status":"ACERTO","target_at":"2026-12-02T12:02:00+00:00","entry_price":1.1,"final_price":1.2}
    def test_result_matches_exact_advertised_event(self):
        for status,word in (("ACERTO","GREEN"),("ERRO","RED"),("EMPATE","EMPATE"),("SEM_DADOS","SEM DADOS")):
            messages=list(result_messages(self.receipt,[dict(self.row,status=status)]))
            self.assertEqual(len(messages),1)
            self.assertEqual(messages[0][0],1)
            self.assertIn(word,messages[0][1])
            self.assertIn("#example",messages[0][1])
        for row in (dict(self.row,status="PENDENTE"),dict(self.row,observed_at=self.entry),dict(self.row,direction="PUT")):
            self.assertEqual(list(result_messages(self.receipt,[row])),[])
        self.assertEqual(list(result_messages(self.receipt,[self.row,self.row])),[])
    def test_daily_counts_all_statuses(self):
        msg=daily_message(date(2026,12,2),[self.row,dict(self.row,status="ERRO"),dict(self.row,status="EMPATE")])
        self.assertIn("Oportunidades distintas: 1",msg)
        self.assertIn("50.0%",msg)
        self.assertIn("GREEN: 1 | RED: 1 | EMPATE: 1",msg)
    def test_receipt_only_after_accepted_alert(self):
        now=datetime.fromisoformat(self.obs)
        event={"asset":"FOREX:EURUSD","direction":"CALL","profile":"conservador","event_at":self.obs,"entry_at":self.entry}
        sender=Mock(return_value="unconfirmed")
        receipt=Mock()
        with patch.dict("os.environ",{"TELEGRAM_ALERTS_ENABLED":"true"}):
            notify_group_events([event],now,sender,pending={},receipt=receipt)
            receipt.assert_not_called()
            sender.return_value="sent"
            notify_group_events([event],now,sender,pending={},receipt=receipt)
        receipt.assert_called_once()
        self.assertIn(receipt.call_args.args[0],sender.call_args.args[0])
