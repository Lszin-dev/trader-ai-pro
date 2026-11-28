import os
import unittest
from unittest.mock import patch, Mock
from datetime import datetime, timezone
from telegram_alerts import notify_research, send_text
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
