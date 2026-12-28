from datetime import datetime
from unittest import TestCase
from unittest.mock import Mock,patch
import m1_demo as m
import m1_private as p


class PrivateTests(TestCase):
    def setUp(self):
        self.now=datetime.fromisoformat("2026-12-28T09:05:04-03:00")
        self.clock=lambda:self.now
        env=patch.dict(p.os.environ,dict(TELEGRAM_BOT_TOKEN="dummy",TELEGRAM_CHAT_ID="-20",
            TELEGRAM_CALENDAR_ADMIN_ENABLED="true",TELEGRAM_ADMIN_CHAT_ID="22",
            TELEGRAM_ALERTS_ENABLED="true",RESEARCH_ENABLED="true"),clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.event=dict(asset=m.ASSET,direction="CALL",profile="equilibrado",
                        event_at=self.now.isoformat(),entry_at="2026-12-28T09:06:00-03:00")
        self.item=m.build([self.event],[],self.now)[0]
        self.db=Mock()
        self.db.rpc.return_value.execute.return_value.data=[]
        self.claim=self.db.table.return_value.upsert.return_value.execute.return_value
        self.claim.data=[{}]
        reset=patch.object(p,"_last",None)
        reset.start()
        self.addCleanup(reset.stop)

    def test_allowlist(self):
        for model in m.NAMES:
            item=dict(self.item,model=model,sources=[(model,self.event["event_at"])])
            self.assertEqual(p.selected(item),model in (m.LAB,m.VERSIONS["equilibrado"]))
        self.assertFalse(p.selected(dict(self.item,expiry=5)))
        self.assertFalse(p.selected(dict(self.item,sources=self.item["sources"]*2)))

    def test_destination(self):
        self.assertTrue(p.status(self.now)["configured"])
        self.assertNotIn("dummy",str(p.status(self.now)))
        for value in ("", "-20","-99","@bad"):
            with patch.dict(p.os.environ,TELEGRAM_ADMIN_CHAT_ID=value):
                self.assertIsNone(p.destination())
        with patch.dict(p.os.environ,M1_PRIVATE_TOP2_ENABLED="false"):
            self.assertIsNone(p.destination())

    def test_group_first_and_locks(self):
        with patch.object(p.threading,"Thread") as thread,patch.object(m,"_publish_one",return_value="sent") as group:
            for status in ("duplicate","unconfirmed","expired","error"):
                group.return_value=status
                m.publish([self.event],[],self.clock,self.db)
            group.return_value="sent"
            self.db.rpc.return_value.execute.return_value.data=[self.item["model"]]
            m.publish([self.event],[],self.clock,self.db)
            thread.assert_not_called()
            self.db.rpc.return_value.execute.return_value.data=[]
            self.assertEqual(m.publish([self.event],[],self.clock,self.db),"sent")
            thread.return_value.start.assert_called_once()

    def test_group_preserved_on_failure(self):
        with patch.object(p,"after_group",side_effect=RuntimeError()),patch.object(m,"_publish_one",return_value="sent"):
            self.assertEqual(m.publish([self.event],[],self.clock,self.db),"sent")

    def test_no_replay_private(self):
        with patch.object(p,"_client",return_value=self.db),patch.object(p,"_post",return_value="sent") as send:
            self.assertEqual(p._mirror(self.item,self.clock,m.timely),"sent")
            msg=send.call_args.args[0]
            for part in ("09:06:00","09:07:00","Balanceado","CALL","DEMO",self.item["reference"]):
                self.assertIn(part,msg)
            self.claim.data=[]
            self.assertEqual(p._mirror(self.item,self.clock,m.timely),"duplicate")
            send.assert_called_once()
            self.assertTrue(self.db.table.return_value.upsert.call_args.args[0]["delivery_key"].startswith("private-m1:"))

    def test_late_and_expired(self):
        with patch.object(p,"_client",return_value=self.db),patch.object(p,"_post") as send:
            self.assertEqual(p._mirror(self.item,self.clock,Mock(side_effect=[True,False])),"expired")
            self.assertEqual(p._mirror(self.item,lambda:p.END,m.timely),"skipped")
            send.assert_not_called()

    def test_notify_and_verify(self):
        with patch.object(p.requests,"post") as post:
            post.return_value.status_code=200
            chat={"id":22,"type":"private"}
            post.return_value.json.return_value={"ok":True,"result":{"chat":chat}}
            self.assertEqual(p._post("test",p.destination()),"sent")
            self.assertIs(post.call_args.kwargs["json"]["disable_notification"],False)
            chat["type"]="group"
            self.assertEqual(p._post("test",p.destination()),"unconfirmed")
            post.side_effect=TimeoutError()
            self.assertEqual(p._post("test",p.destination()),"unconfirmed")
            self.assertEqual(post.call_count,3)
