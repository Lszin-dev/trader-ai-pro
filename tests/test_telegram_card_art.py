import unittest
import json
from unittest.mock import Mock,patch
from telegram_card_art import result_card
from telegram_alerts import send_result_card

class TelegramCardTests(unittest.TestCase):
    def test_png_header(self):
        for status in ("GREEN","RED"):
            self.assertTrue(result_card(status).startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertNotEqual(result_card("GREEN"),result_card("RED"))

    def test_one_upload_with_reply(self):
        session=Mock()
        session.post.return_value.status_code=200
        session.post.return_value.json.return_value={"ok":True}
        with patch.dict("os.environ",{"TELEGRAM_BOT_TOKEN":"test","TELEGRAM_CHAT_ID":"-100123","TELEGRAM_RESULT_CARDS_ENABLED":"true"}):
            self.assertEqual(send_result_card("TRADER AI PRO | 🟢 GREEN SIMULADO","GREEN",session,reply_to={"chat_id":"-100123","message_id":42}),"sent")
        session.post.assert_called_once()
        args,kwargs=session.post.call_args
        self.assertTrue(args[0].endswith("/sendPhoto"))
        self.assertIn("SIMULADO",kwargs["data"]["caption"])
        self.assertEqual(json.loads(kwargs["data"]["reply_parameters"])["message_id"],42)
        self.assertEqual(kwargs["files"]["photo"][2],"image/png")

    def test_ambiguous_delivery_not_repeated(self):
        session=Mock()
        session.post.side_effect=TimeoutError
        with patch.dict("os.environ",{"TELEGRAM_BOT_TOKEN":"test","TELEGRAM_CHAT_ID":"-100123","TELEGRAM_RESULT_CARDS_ENABLED":"true"}):
            self.assertEqual(send_result_card("demo","RED",session),"unconfirmed")
        session.post.assert_called_once()
