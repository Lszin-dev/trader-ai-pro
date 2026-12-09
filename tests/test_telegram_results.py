import unittest
from datetime import datetime,timezone,date
from unittest.mock import Mock,patch
from telegram_results import result_messages,daily_message,send_result_reply,record_signal_receipt
from telegram_alerts import notify_group_events,send_text

class ResultTests(unittest.TestCase):
    def setUp(self):
        self.obs="2026-12-02T12:00:05+00:00"
        self.entry="2026-12-02T12:01:00+00:00"
        self.receipt={"reference":"example","asset":"FOREX:EURUSD","direction":"CALL","entry":self.entry,"members":[["conservador",self.obs]]}
        self.row={"provider":"twelvedata","ativo":"FOREX:EURUSD","direction":"CALL","entry_at":self.entry,
                  "observed_at":self.obs,"strategy_version":"technical-v2.1","expiration_minutes":1,
                  "status":"ACERTO","target_at":"2026-12-02T12:02:00+00:00","entry_price":1.1,"final_price":1.2}
    def test_result_matches_exact_advertised_event(self):
        for status,word in (("ACERTO","GREEN SIMULADO"),("ERRO","RED SIMULADO"),("EMPATE","EMPATE"),("SEM_DADOS","SEM DADOS")):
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
        self.assertIn(receipt.call_args.args[0][:12],sender.call_args.args[0])

    def test_capture_and_reply_without_cross_group(self):
        session=Mock()
        session.post.return_value.status_code=200
        session.post.return_value.json.return_value={"ok":True,"result":{"message_id":42,"chat":{"id":-100123}}}
        receipt={}
        with patch.dict("os.environ",{"TELEGRAM_BOT_TOKEN":"test","TELEGRAM_CHAT_ID":"-100123"}):
            self.assertEqual(send_text("signal",session,capture=receipt),"sent")
            self.assertEqual(receipt,{"message_id":42,"chat_id":"-100123"})
            self.assertEqual(send_text("GREEN",session,reply_to=receipt),"sent")
            payload=session.post.call_args.kwargs["json"]
            self.assertEqual(payload["reply_parameters"],{"message_id":42,"allow_sending_without_reply":True})
            self.assertEqual(payload["chat_id"],"-100123")
            self.assertEqual(send_text("RED",session,reply_to={"message_id":42,"chat_id":"-100456"}),"wrong_group")
            self.assertEqual(session.post.call_count,2)

    def test_original_message_identity_persisted(self):
        db=Mock()
        link={"message_id":42,"chat_id":"-100123"}
        record_signal_receipt("example","FOREX:EURUSD","CALL",self.entry,[("conservador",self.obs)],client=db,telegram_message=link)
        self.assertEqual(db.table.return_value.upsert.call_args.args[0]["payload"]["telegram_message"],link)

    def test_group_alert_passes_accepted_message_identity(self):
        now=datetime.fromisoformat(self.obs)
        event={"asset":"FOREX:EURUSD","direction":"CALL","profile":"conservador","event_at":self.obs,"entry_at":self.entry}
        receipt=Mock()
        def fake_send(message,*,capture):
            capture.update({"message_id":42,"chat_id":"-100123"})
            return "sent"
        with patch.dict("os.environ",{"TELEGRAM_ALERTS_ENABLED":"true","TELEGRAM_BOT_TOKEN":"test","TELEGRAM_CHAT_ID":"-100123"}):
            with patch("telegram_alerts.send_text",side_effect=fake_send):
                self.assertEqual(notify_group_events([event],now,pending={},receipt=receipt),"sent")
        self.assertEqual(receipt.call_args.kwargs["telegram_message"],{"message_id":42,"chat_id":"-100123"})

    def test_results_reply_to_original_and_legacy_fallback(self):
        link={"message_id":42,"chat_id":"-100123"}
        with patch("telegram_results.send_text",return_value="sent") as sender:
            for status in ("GREEN","RED","EMPATE","SEM DADOS"):
                self.assertEqual(send_result_reply(status,dict(self.receipt,telegram_message=link)),"sent")
                sender.assert_called_with(status,reply_to=link)
            send_result_reply("GREEN",self.receipt)
            self.assertIn("sem vínculo disponível",sender.call_args.args[0])
            self.assertEqual(sender.call_args.kwargs,{})

    def test_daily_distinct_expiry_does_not_count_profiles_twice(self):
        rows=[self.row,dict(self.row,strategy_version="experimental-balanced-v1"),
              dict(self.row,expiration_minutes=5,status="ERRO"),
              dict(self.row,expiration_minutes=5,status="ERRO",strategy_version="experimental-balanced-v1")]
        msg=daily_message(date(2026,12,2),rows)
        self.assertIn("Avaliações sem duplicar perfis: 2",msg)
        self.assertIn("GREEN: 1  |  🔴 RED: 1",msg)
        self.assertIn("Assertividade sem duplicar perfis: 50.0%",msg)
        self.assertIn("GREEN: 2 | RED: 2 | EMPATE: 0",msg)

    def test_daily_conflicting_outcomes_are_not_decisive(self):
        msg=daily_message(date(2026,12,2),[self.row,dict(self.row,status="ERRO",strategy_version="experimental-balanced-v1")])
        self.assertIn("Divergentes: 1",msg)
        self.assertIn("Assertividade sem duplicar perfis: N/D",msg)

    def test_broker_not_verified_in_result_and_report(self):
        for status,word in (("ACERTO","🟢 GREEN SIMULADO"),("ERRO","🔴 RED SIMULADO")):
            msg=list(result_messages(self.receipt,[dict(self.row,status=status)]))[0][1]
            self.assertIn("RESULTADO A CONFERIR",msg.splitlines()[0])
            self.assertIn(word,msg)
            self.assertIn("Estimativa Twelve Data:",msg)
            self.assertIn("IQ Option: não verificado",msg)
            self.assertIn("Twelve Data/demo",msg)
            self.assertLessEqual(len(msg.splitlines()),8)
        report=daily_message(date(2026,12,3),[self.row])
        self.assertIn("RELATÓRIO SIMULADO",report.splitlines()[0])
        self.assertIn("IQ Option não verificada",report)
        self.assertIn("GREEN: 1",report)
        self.assertIn("RED: 0",report)

    def test_matching_profiles_share_prices_without_losing_names(self):
        receipt=dict(self.receipt,members=[["conservador",self.obs],["equilibrado",self.obs]])
        rows=[self.row,dict(self.row,strategy_version="experimental-balanced-v1")]
        msg=list(result_messages(receipt,rows))[0][1]
        self.assertEqual(msg.count("Preço:"),1)
        self.assertIn("Conservadora, Equilibrada",msg)
        self.assertIn("RESULTADO A CONFERIR",msg.splitlines()[0])
        self.assertIn("GREEN SIMULADO",msg)

    def test_conflicting_profiles_do_not_get_unanimous_green_title(self):
        receipt=dict(self.receipt,members=[["conservador",self.obs],["equilibrado",self.obs]])
        rows=[self.row,dict(self.row,strategy_version="experimental-balanced-v1",status="ERRO",final_price=1.0)]
        msg=list(result_messages(receipt,rows))[0][1]
        self.assertIn("RESULTADOS POR PERFIL",msg.splitlines()[0])
        self.assertNotIn("GREEN",msg.splitlines()[0])
        self.assertIn("GREEN SIMULADO",msg)
        self.assertIn("RED SIMULADO",msg)
        self.assertEqual(msg.count("Preço:"),2)

    def test_unverified_result_is_neutral_single_reply_even_for_large_margin(self):
        link={"message_id":42,"chat_id":"-100123"}
        for status in ("ACERTO","ERRO","EMPATE"):
            message=list(result_messages(self.receipt,[dict(self.row,status=status)]))[0][1]
            with patch("telegram_results.send_text",return_value="sent") as sender:
                with patch("telegram_results.send_result_card") as card:
                    self.assertEqual(send_result_reply(message,dict(self.receipt,telegram_message=link)),"sent")
                    sender.assert_called_once_with(message,reply_to=link)
                    card.assert_not_called()

    def test_small_margin_both_directions_require_review_without_relabeling(self):
        for direction,final,status,label in (
                ("CALL",1.09997,"ERRO","RED SIMULADO"),
                ("CALL",1.10003,"ACERTO","GREEN SIMULADO"),
                ("PUT",1.10005,"ERRO","RED SIMULADO"),
                ("PUT",1.09995,"ACERTO","GREEN SIMULADO"),
                ("CALL",1.1,"EMPATE","EMPATE SIMULADO")):
            with self.subTest(direction=direction,status=status):
                receipt=dict(self.receipt,direction=direction)
                row=dict(self.row,direction=direction,final_price=final,status=status)
                msg=list(result_messages(receipt,[row]))[0][1]
                self.assertIn("RESULTADO A CONFERIR",msg.splitlines()[0])
                self.assertIn(label,msg)
                self.assertIn("aguarda conferência",msg)
                link={"message_id":42,"chat_id":"-100123"}
                with patch("telegram_results.send_text",return_value="sent") as sender:
                    with patch("telegram_results.send_result_card") as card:
                        self.assertEqual(send_result_reply(msg,dict(receipt,telegram_message=link)),"sent")
                        sender.assert_called_once_with(msg,reply_to=link)
                        card.assert_not_called()

    def test_larger_margin_also_requires_review(self):
        row=dict(self.row,final_price=1.09994,status="ERRO")
        msg=list(result_messages(self.receipt,[row]))[0][1]
        self.assertIn("RESULTADO A CONFERIR",msg.splitlines()[0])
        self.assertIn("Estimativa Twelve Data: 🔴 RED SIMULADO",msg)
        self.assertIn("aguarda conferência",msg)
        self.assertNotIn("Margem ≤ 0,5 pip:",msg)
