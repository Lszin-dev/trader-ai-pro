import unittest
from unittest.mock import Mock,patch
from datetime import datetime,timezone,timedelta
import m1_feedback as f
from telegram_alerts import send_text


class Feedback(unittest.TestCase):
    def setUp(self):
        self.db=Mock()
        self.db.rpc.return_value.execute.return_value.data="saved"
        self.cb={"id":"q","data":"m1d:abcdef000000:G","message":{"message_id":2,"chat":{"id":-100}},
                 "from":{"id":12345,"is_bot":False,"first_name":"NotStored"}}
        self.update={"update_id":7,"callback_query":self.cb}
        env=patch.dict(f.os.environ,TELEGRAM_BOT_TOKEN="fake",TELEGRAM_CHAT_ID="-100")
        env.start()
        self.addCleanup(env.stop)

    def handle(self):
        return f.handle(self.update,self.db,"fake","-100")

    def test_keyboard_and_payload(self):
        buttons=f.keyboard("abcdef000000")
        http=Mock()
        http.post.return_value.status_code=200
        http.post.return_value.json.return_value={"ok":True}
        send_text("ok",http,keyboard=buttons)
        self.assertEqual(http.post.call_args.kwargs["json"]["reply_markup"],buttons)
        for row in buttons["inline_keyboard"]:
            for b in row:
                self.cb["data"]=b["callback_data"]
                self.assertIn("registrada",self.handle())
        self.assertEqual([c.args[1]["p_choice"] for c in self.db.rpc.call_args_list],list(f.CHOICES.values()))

    def test_privacy_and_correction(self):
        self.handle()
        args=self.db.rpc.call_args.args[1]
        self.assertNotIn("NotStored",str(args))
        self.assertNotIn(12345,args.values())
        self.assertEqual(len(args["p_voter"]),64)
        self.cb["data"]="m1d:abcdef000000:R"
        self.handle()
        self.assertEqual(args["p_voter"],self.db.rpc.call_args.args[1]["p_voter"])
        self.cb["data"]="m1d:abcdef000001:R"
        self.handle()
        self.assertNotEqual(args["p_voter"],self.db.rpc.call_args.args[1]["p_voter"])

    def test_wrong_group_and_invalid(self):
        self.cb["message"]["chat"]["id"]=-99
        self.handle()
        self.cb["message"]["chat"]["id"]=-100
        self.cb["from"]["is_bot"]=True
        self.handle()
        self.cb["from"]["is_bot"]=False
        self.cb["data"]="m1d:abcdef000000:XXX"
        self.handle()
        self.db.rpc.assert_not_called()

    def test_no_webhook_takeover(self):
        with patch.dict(f.STATE),patch.object(f,"api",return_value={"url":"existing"}) as api:
            f.listen(datetime.now(timezone.utc)+timedelta(hours=1),lambda: True)
            self.assertEqual(f.STATE["listener"],"webhook_present")
            api.assert_called_once()

    def test_no_early_acceptance(self):
        self.db.rpc.return_value.execute.return_value.data="early"
        self.assertIn("Aguarde",self.handle())

    def test_other_updates_not_acknowledged_or_blocking(self):
        handled=set()
        old={"update_id":6,"message":{}}
        with patch.object(f,"api") as api:
            for _ in range(2):
                self.assertEqual(f.process_batch([old,self.update],handled,self.db,"fake","-100"),(None,True))
            self.assertEqual(f.process_batch([self.update],handled,self.db,"fake","-100"),(8,False))
            api.assert_called_once()
            self.db.rpc.assert_called_once()

    def test_stop_offset_at_unrelated_update(self):
        with patch.object(f,"api"):
            nxt=dict(self.update,update_id=9)
            self.assertEqual(f.process_batch([self.update,{"update_id":8},nxt],set(),self.db,"fake","-100"),(8,True))
            self.assertEqual(self.db.rpc.call_count,2)

    def test_four_brt_shifts(self):
        for hour in (0,6,12,18):
            local=datetime(2026,12,22,hour,tzinfo=f.BRT)
            utc=local.astimezone(timezone.utc)
            self.assertEqual(f.shift_start(utc),local)
            self.assertEqual(f.shift_start(utc-timedelta(seconds=1)),local-timedelta(hours=6))
            self.assertEqual(f.shift_start(utc+timedelta(hours=5,minutes=59)),local)
            with patch.dict(f.STATE,paused=["test"],shift_start=local.isoformat()):
                self.assertEqual(f.snapshot(utc)["paused"],["test"])
                self.assertEqual(f.snapshot(utc+timedelta(hours=6))["paused"],[])
