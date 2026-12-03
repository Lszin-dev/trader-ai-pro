import os
import unittest
from unittest.mock import patch, Mock
from datetime import datetime, timezone, timedelta
from telegram_alerts import format_telegram_html, notify_research, send_text, notify_group_events, discover_group, notify_prealert, expire_prealerts
from research import create_trials

class TelegramTests(unittest.TestCase):
    def test_only_new_rows_and_fresh_event(self):
        now=datetime(2026,11,30,12,0,5,tzinfo=timezone.utc)
        rows=create_trials("twelvedata","FOREX:EURUSD",datetime(2026,11,30,11,59,tzinfo=timezone.utc),now,"CALL",88,{})
        sender=Mock(return_value="sent")
        with patch.dict(os.environ,{"TELEGRAM_ALERTS_ENABLED":"true"}):
            self.assertEqual(notify_research(rows,[],now,sender),"duplicate_or_unconfirmed")
            self.assertEqual(notify_research(rows,rows,now,sender),"sent")
            self.assertEqual(notify_research(rows,rows,now.replace(minute=1),sender),"expired")
        sender.assert_called_once()
        self.assertIn("Pesquisa simulada",sender.call_args.args[0])
    def test_disabled(self):
        with patch.dict(os.environ,{"TELEGRAM_ALERTS_ENABLED":"false"}):
            self.assertEqual(notify_research([],[]),"disabled")
    def test_no_token_leak_on_error(self):
        session=Mock()
        session.post.side_effect=RuntimeError("secret")
        with patch.dict(os.environ,{"TELEGRAM_BOT_TOKEN":"secret","TELEGRAM_CHAT_ID":"123"}):
            with self.assertLogs("telegram_alerts",level="WARNING") as log:
                self.assertEqual(send_text("test",session),"unconfirmed")
            self.assertNotIn("secret",str(log.output))

    def test_group_negative_id_and_sound(self):
        session=Mock()
        session.post.return_value.status_code=200
        session.post.return_value.json.return_value={"ok":True}
        with patch.dict(os.environ,{"TELEGRAM_BOT_TOKEN":"secret","TELEGRAM_CHAT_ID":"-100123456"}):
            self.assertEqual(send_text("test",session),"sent")
        payload=session.post.call_args.kwargs["json"]
        self.assertEqual(payload["chat_id"],"-100123456")
        self.assertFalse(payload["disable_notification"])

    def test_group_batch_no_stale_alert_and_dedup(self):
        now=datetime(2026,11,30,12,0,5,tzinfo=timezone.utc)
        event={"asset":"FOREX:EURUSD","direction":"CALL","profile":"equilibrado",
               "event_at":now.isoformat(),"entry_at":"2026-11-30T12:01:00+00:00"}
        sender=Mock(return_value="sent")
        with patch.dict(os.environ,{"TELEGRAM_ALERTS_ENABLED":"true"}):
            self.assertEqual(notify_group_events([event,event,dict(event,profile="exploratorio")],now,sender),"sent")
            self.assertEqual(notify_group_events([event],now.replace(minute=1),sender),"expired_or_empty")
        sender.assert_called_once()
        message = sender.call_args.args[0]
        self.assertIn("Equilibrada, Exploratória", message)
        self.assertIn("Entrada estimada (demo): 30/11 · 09:01:00", message)
        self.assertIn("Vencimento M1: 30/11 · 09:02:00", message)
        self.assertIn("Vencimento M5: 30/11 · 09:06:00", message)
        self.assertIn("após esse horário, descarte", message)
        self.assertIn("sincronização com a IQ Option não verificada", message)

    def test_group_minimum_lead_and_midnight_rollover(self):
        now = datetime(2026,12,1,2,58,40,tzinfo=timezone.utc)
        event = {"asset":"FOREX:EURUSD","direction":"PUT","profile":"conservador",
                 "event_at":now.isoformat(),"entry_at":"2026-12-01T02:59:00+00:00"}
        sender = Mock(return_value="sent")
        with patch.dict(os.environ,{"TELEGRAM_ALERTS_ENABLED":"true"}):
            self.assertEqual(notify_group_events([event], now.replace(second=51), sender), "expired_or_empty")
            sender.assert_not_called()
            self.assertEqual(notify_group_events([event], now.replace(second=50), sender), "sent")
        message = sender.call_args.args[0]
        self.assertIn("Entrada estimada (demo): 30/11 · 23:59:00", message)
        self.assertIn("Vencimento M1: 01/12 · 00:00:00", message)
        self.assertIn("Vencimento M5: 01/12 · 00:04:00", message)

    def test_explicit_group_pairing(self):
        session=Mock()
        session.post.return_value.status_code=200
        session.post.return_value.json.return_value={"ok":True,"result":[
            {"message":{"chat":{"type":"private","id":123},"text":"/vincular abcdefghijkl"}},
            {"message":{"chat":{"type":"supergroup","id":-100123},"text":"/vincular@bot abcdefghijkl"}}]}
        with patch.dict(os.environ,{"TELEGRAM_BOT_TOKEN":"secret","TELEGRAM_CHAT_ID":"","TELEGRAM_SETUP_CODE":"abcdefghijkl"}):
            self.assertEqual(discover_group(session),"-100123")

    def test_prealert_independent_and_cooldown(self):
        now = datetime(2026,12,2,12,0,30,tzinfo=timezone.utc)
        candle = now.replace(second=0)
        candidates = {"conservador":{"candidate":"CALL","confirmations":1},
                      "equilibrado":{"candidate":"CALL","confirmations":1},
                      "exploratorio":{"candidate":"PUT","confirmations":2}}
        sender = Mock(return_value="sent")
        state = {}
        with patch.dict(os.environ,{"TELEGRAM_ALERTS_ENABLED":"true","TELEGRAM_PREALERT_ENABLED":"true"}):
            self.assertEqual(notify_prealert("FOREX:EURUSD",candidates,[{"direction":"CALL"}],2,candle,now,sender,state,pending={}),"no_preview")
            self.assertEqual(notify_prealert("FOREX:EURUSD",candidates,[],2,candle,now,sender,state),"sent")
            self.assertEqual(notify_prealert("FOREX:EURUSD",candidates,[],2,candle,now,sender,state),"no_preview")
            self.assertEqual(notify_prealert("FOREX:EURUSD",candidates,[],2,candle,now.replace(minute=4),sender,state),"stale")
        sender.assert_called_once()
        self.assertIn("Conservadora, Equilibrada",sender.call_args.args[0])
        self.assertIn("sem horário de entrada definido",sender.call_args.args[0])
        self.assertIn("09:05:30",sender.call_args.args[0])
        self.assertNotIn("Possível direção: PUT",sender.call_args.args[0])

    def test_preview_lifecycle_confirm_or_expire(self):
        now = datetime(2026,12,2,12,0,30,tzinfo=timezone.utc)
        candle = now.replace(second=0)
        candidates = {"conservador":{"candidate":"CALL","confirmations":1}}
        sender = Mock(return_value="sent")
        pending, state = {}, {}
        with patch.dict(os.environ,{"TELEGRAM_ALERTS_ENABLED":"true","TELEGRAM_PREALERT_ENABLED":"true"}):
            self.assertEqual(notify_prealert("FOREX:EURUSD",candidates,[],2,candle,now,sender,state,pending),"sent")
            key = ("FOREX:EURUSD","CALL")
            ident = pending[key]["id"]
            self.assertIn(ident,sender.call_args.args[0])
            observed = now + timedelta(minutes=2)
            event = {"asset":key[0],"direction":key[1],"profile":"conservador",
                     "event_at":observed.isoformat(),"entry_at":"2026-12-02T12:03:00+00:00"}
            self.assertEqual(notify_group_events([event],observed,sender,pending),"sent")
            self.assertIn("Pré-alerta confirmado: #"+ident,sender.call_args.args[0])
            self.assertEqual(expire_prealerts(now+timedelta(minutes=5),sender,pending),"no_expired")
            later = now + timedelta(minutes=6)
            self.assertEqual(notify_prealert(key[0],candidates,[],2,later.replace(second=0),later,sender,state,pending),"sent")
            ident2 = pending[key]["id"]
            self.assertEqual(expire_prealerts(later+timedelta(seconds=299),sender,pending),"no_expired")
            self.assertEqual(expire_prealerts(later+timedelta(seconds=300),sender,pending),"sent")
            self.assertIn(ident2,sender.call_args.args[0])
            self.assertIn("Cancelado",sender.call_args.args[0])
            self.assertEqual(expire_prealerts(later+timedelta(seconds=301),sender,pending),"no_expired")
        self.assertEqual(sender.call_count,4)

    def test_preview_and_terminal_messages_reply_to_correct_parent(self):
        now=datetime(2026,12,2,12,0,5,tzinfo=timezone.utc)
        pending,state={},{}
        candidates={"conservador":{"candidate":"CALL","confirmations":1},
                    "exploratorio":{"candidate":"PUT","confirmations":1}}
        sent=[]
        def fake_send(message,**kwargs):
            sent.append((message,kwargs.copy()))
            if "capture" in kwargs:
                kwargs["capture"].update({"chat_id":"-100123","message_id":len(sent)})
            return "sent"
        with patch.dict(os.environ,{"TELEGRAM_ALERTS_ENABLED":"true","TELEGRAM_PREALERT_ENABLED":"true","TELEGRAM_BOT_TOKEN":"test","TELEGRAM_CHAT_ID":"-100123"}), patch("telegram_alerts.send_text",side_effect=fake_send):
            self.assertEqual(notify_prealert("FOREX:EURUSD",candidates,[],2,now.replace(second=0),now,state=state,pending=pending),"sent")
            call=pending[("FOREX:EURUSD","CALL")]
            put=pending[("FOREX:EURUSD","PUT")]
            self.assertNotEqual(call["telegram_message"],put["telegram_message"])
            observed=now+timedelta(minutes=2)
            event={"asset":"FOREX:EURUSD","direction":"CALL","profile":"conservador","event_at":observed.isoformat(),"entry_at":"2026-12-02T12:03:00+00:00"}
            receipt=Mock()
            self.assertEqual(notify_group_events([event],observed,pending=pending,receipt=receipt),"sent")
            self.assertEqual(sent[-1][1]["reply_to"],call["telegram_message"])
            self.assertNotIn(("FOREX:EURUSD","CALL"),pending)
            self.assertEqual(receipt.call_args.kwargs["telegram_message"]["message_id"],3)
            self.assertEqual(expire_prealerts(now+timedelta(minutes=5),pending=pending),"sent")
            self.assertEqual(sent[-1][1]["reply_to"],put["telegram_message"])
            self.assertIn(put["id"],sent[-1][0])
            self.assertNotIn(call["id"],sent[-1][0])
            self.assertEqual(expire_prealerts(now+timedelta(minutes=6),pending=pending),"no_expired")
        self.assertEqual(len(sent),4)

    def test_late_confirmation_does_not_cancel_new_signal(self):
        now=datetime(2026,12,2,12,0,5,tzinfo=timezone.utc)
        pending,state={},{}
        candidates={"conservador":{"candidate":"CALL","confirmations":1}}
        sender=Mock(return_value="sent")
        with patch.dict(os.environ,{"TELEGRAM_ALERTS_ENABLED":"true","TELEGRAM_PREALERT_ENABLED":"true"}):
            self.assertEqual(notify_prealert("FOREX:EURUSD",candidates,[],2,now.replace(second=0),now,sender,state,pending),"sent")
            observed=now+timedelta(minutes=5,seconds=10)
            event={"asset":"FOREX:EURUSD","direction":"CALL","profile":"conservador","event_at":observed.isoformat(),"entry_at":"2026-12-02T12:06:00+00:00"}
            self.assertEqual(notify_group_events([event],observed,sender,pending),"sent")
            self.assertIn("já venceu",sender.call_args.args[0])
            ref=pending[("FOREX:EURUSD","CALL")]["later_signal_reference"]
            self.assertEqual(expire_prealerts(observed,sender,pending),"sent")
            self.assertIn(ref,sender.call_args.args[0])
            self.assertIn("NÃO cancela outros sinais confirmados",sender.call_args.args[0])
            self.assertNotIn("Cancelado:",sender.call_args.args[0])

    def test_professional_html_escapes_dynamic_values(self):
        message="✅ TRADER AI PRO | SINAL CONFIRMADO\n💱 Ativo: EUR/USD <test> & x\n⚠️ Pesquisa/demo"
        rendered=format_telegram_html(message)
        self.assertIn("<b>✅ TRADER AI PRO | SINAL CONFIRMADO</b>",rendered)
        self.assertIn("<b>💱 Ativo:</b> EUR/USD &lt;test&gt; &amp; x",rendered)
        self.assertIn("<i>⚠️ Pesquisa/demo</i>",rendered)
        self.assertNotIn("<test>",rendered)
        self.assertEqual(format_telegram_html("plain <text>"),"plain &lt;text&gt;")

    def test_html_delivery_preserves_reply_identity(self):
        session=Mock()
        session.post.return_value.status_code=200
        session.post.return_value.json.return_value={"ok":True,"result":{"message_id":42,"chat":{"id":-100123}}}
        capture={}
        with patch.dict(os.environ,{"TELEGRAM_BOT_TOKEN":"test","TELEGRAM_CHAT_ID":"-100123"}):
            self.assertEqual(send_text("🟢 TRADER AI PRO | GREEN\n💱 Ativo: EUR/USD",session,capture=capture,reply_to={"message_id":41,"chat_id":"-100123"}),"sent")
        payload=session.post.call_args.kwargs["json"]
        self.assertEqual(payload["parse_mode"],"HTML")
        self.assertIn("<b>",payload["text"])
        self.assertEqual(payload["reply_parameters"]["message_id"],41)
        self.assertEqual(capture,{"message_id":42,"chat_id":"-100123"})
