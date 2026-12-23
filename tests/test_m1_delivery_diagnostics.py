import os
import unittest
from unittest.mock import Mock,patch
import m1_demo as m
from telegram_results import _send_once


class Delivery(unittest.TestCase):
    def setUp(self):
        self.http=Mock()
        self.d={}
        self.env=patch.dict(os.environ,TELEGRAM_BOT_TOKEN="dummy",TELEGRAM_CHAT_ID="-100")
        self.env.start()
        self.addCleanup(self.env.stop)
        self.sleep=patch.object(m.time,"sleep")
        self.sleep.start()
        self.addCleanup(self.sleep.stop)

    def send(self,valid=True):
        return m._send_checked("message",self.d,lambda:valid,session=self.http)

    def response(self,status,wait=1):
        r=Mock(status_code=status)
        r.json.return_value={"ok":status==200,"parameters":{"retry_after":wait},"description":"PRIVATE"}
        return r

    def test_429_single_retry(self):
        self.http.post.side_effect=[self.response(429),self.response(200)]
        self.assertEqual(self.send(),"sent")
        self.assertEqual(self.d["first_429_wait"],1)
        self.assertEqual(self.d["http"],200)
        self.assertNotIn("PRIVATE",str(self.d))

    def test_no_repeat_on_ambiguous_or_long_delay(self):
        for x in [RuntimeError("dummy"),self.response(500),self.response(429,12),self.response(400)]:
            self.d.clear()
            self.http.post.reset_mock()
            self.http.post.side_effect=[x]
            self.assertEqual(self.send(),"unconfirmed")
            self.http.post.assert_called_once()
            self.assertNotIn("dummy",str(self.d))

    def test_expired_during_wait(self):
        self.http.post.return_value=self.response(429)
        self.assertEqual(self.send(False),"unconfirmed")
        self.http.post.assert_called_once()
        self.assertEqual(self.d["retry_skipped"],"stale")

    def test_repeat_rejection_bounded(self):
        self.http.post.return_value=self.response(429)
        self.assertEqual(self.send(),"unconfirmed")
        self.assertEqual(self.http.post.call_count,2)

    def test_state_and_reference_saved_together(self):
        db=Mock()
        table=db.table.return_value
        table.upsert.return_value.execute.return_value.data=[{}]
        _send_once(db,"m1demo:test","market","text",lambda x:"sent",payload={"reference":"test"},
                   diagnostic={"http":200},capture={"message_id":2})
        change=table.update.call_args.args[0]
        self.assertEqual(change["state"],"sent")
        self.assertEqual(change["payload"]["telegram_message"]["message_id"],2)
        self.assertEqual(change["payload"]["delivery"]["http"],200)
        self.assertEqual(change["payload"]["reference"],"test")
