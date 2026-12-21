import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock,patch
import os
import m1_demo as m
from expiry_lab import record_independent


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,21,13,0,5,tzinfo=timezone.utc)
        self.entry=self.now.replace(second=0)+timedelta(minutes=1)
        self.event=dict(asset=m.ASSET,direction="PUT",profile="conservador",
                        event_at=self.now.isoformat(),entry_at=self.entry.isoformat())
        self.lab=dict(ativo=m.ASSET,provider="twelvedata",direction="PUT",
            strategy_version=m.LAB,expiration_minutes=1,status="PENDENTE",
            eligible=True,entry_at=self.entry.isoformat(),observed_at=self.now.isoformat(),
            target_at=(self.entry+timedelta(minutes=1)).isoformat(),
            features=dict(independent=True,confirmations=2,quote_timestamp=self.now.isoformat()))
        env=patch.dict(os.environ,dict(TELEGRAM_BOT_TOKEN="fake",TELEGRAM_CHAT_ID="-123",
            TELEGRAM_ALERTS_ENABLED="true", RESEARCH_ENABLED="true"),clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.db=Mock()
        self.insert=self.db.table.return_value.upsert
        self.insert.return_value.execute.return_value.data=[{"ok":True}]
        self.send=Mock(return_value="sent")

    def dispatch(self,events,ind,clock=None):
        return m.publish(events,ind,clock or (lambda:self.now),self.db,self.send)

    def test_hold_blocks_all_origins_even_when_enabled(self):
        with patch.object(m,"QUALITY_HOLD",True), patch.dict(os.environ,M1_DEMO_ENABLED="true"):
            self.assertTrue(m.configured())
            self.assertFalse(m.armed())
            for events,lab in (([self.event],[]),([],[self.lab]),([self.event],[self.lab])):
                self.dispatch(events,lab)
            self.db.table.assert_not_called()
            self.send.assert_not_called()

    def test_no_replay_after_resume(self):
        later=self.now+timedelta(minutes=5)
        self.dispatch([self.event],[self.lab],lambda:later)
        self.send.assert_not_called()
        self.db.table.assert_not_called()

    def test_regular(self):
        self.assertEqual(self.dispatch([self.event],[]),"sent")
        msg=self.send.call_args.args[0]
        self.assertNotIn(m.TAG,msg)
        self.assertNotIn("M5",msg)
        self.assertIn("10:01:00",msg)
        self.assertIn("10:02:00",msg)

    def test_experimental_alone(self):
        self.assertEqual(self.dispatch([],[self.lab]),"sent")
        text=self.send.call_args.args[0]
        self.assertIn("Horizonte Independente",text)
        self.assertIn(m.TAG,text)
        self.assertNotIn("M5",text)

    def test_joint_one_message(self):
        self.dispatch([self.event,self.event],[self.lab])
        self.send.assert_called_once()
        msg=self.send.call_args.args[0]
        self.assertIn("M1 padrão + Horizonte",msg)
        self.assertIn(m.TAG,msg)

    def test_conflict(self):
        self.dispatch([self.event],[dict(self.lab,direction="CALL")])
        self.send.assert_not_called()

    def test_m5_and_unconfirmed(self):
        for change in [dict(strategy_version="lab-independent-m5-v1"),dict(expiration_minutes=5),
                       dict(eligible=False),dict(features=dict(independent=True,confirmations=1)),
                       dict(provider="other"),dict(status="ACERTO")]:
            self.dispatch([],[dict(self.lab,**change)])
        self.send.assert_not_called()

    def test_stale(self):
        self.dispatch([self.event],[],lambda:self.now+timedelta(seconds=16))
        self.send.assert_not_called()

    def test_delayed_claim(self):
        clock=Mock(side_effect=[self.now,self.now+timedelta(seconds=50)])
        self.dispatch([self.event],[],clock)
        self.send.assert_not_called()

    def test_duplicate_not_replayed(self):
        self.insert.return_value.execute.return_value.data=[]
        self.assertEqual(self.dispatch([],[self.lab]),"duplicate")
        self.send.assert_not_called()

    def test_off(self):
        for key in ("M1_DEMO_ENABLED","TELEGRAM_ALERTS_ENABLED","RESEARCH_ENABLED","LAB_HORIZONS_ENABLED"):
            with patch.dict(os.environ,{key:"false"}):
                self.dispatch([self.event],[self.lab])
        self.send.assert_not_called()

    def test_period(self):
        self.assertFalse(m.active(m.START-timedelta(seconds=1)))
        self.assertFalse(m.active(m.STOP))
        self.assertTrue(m.active(self.now))

    def test_closed(self):
        with patch.object(m,"can_schedule",return_value=False):
            self.dispatch([self.event],[self.lab])
        self.send.assert_not_called()

    def test_cross_results(self):
        item=m.build([self.event],[self.lab],self.now)
        lab=dict(self.lab,status="ACERTO")
        regular=dict(lab,strategy_version="technical-v2.1")
        self.assertIsNone(m.result_text(item,[regular]))
        self.assertIsNone(m.result_text(item,[regular,dict(lab,expiration_minutes=5)]))
        self.assertIn("GREEN SIMULADO",m.result_text(item,[regular,lab]))
        self.assertIn("DIVERGÊNCIA",m.result_text(item,[regular,dict(lab,status="ERRO")]))

    def test_only_inserted_independent(self):
        new=[]
        self.insert.return_value.execute.return_value.data=[self.lab]
        with patch("expiry_lab.independent_rows",return_value=[self.lab]):
            record_independent(self.db,m.ASSET,None,None,None,self.now,new)
        self.assertEqual(new,[self.lab])

    def test_shadow_never_mislabeled(self):
        self.dispatch([dict(self.event,profile="exploratorio")],[])
        text=self.send.call_args.args[0]
        self.assertIn(m.TAG,text)
        self.assertNotIn("padrão",text)

    @patch.object(m,"QUALITY_HOLD",True)
    def test_result_reply_and_no_retry(self):
        item=m.build([],[self.lab],self.now)
        item["telegram_message"]={"chat_id":"-123","message_id":33}
        row={"delivery_key":"m1demo:"+item["reference"],"state":"sent","payload":item}
        cursor=Mock()
        for method in ("select","eq","limit"):
            getattr(cursor,method).return_value=cursor
        cursor.execute.return_value.data=[dict(self.lab,status="ACERTO")]
        self.db.table.return_value=cursor
        with patch.object(m,"_pages",return_value=[row]),patch.object(m,"_send_once") as once,patch.object(m,"send_text") as send:
            m.poll(self.now,self.db)
            once.assert_not_called()
            m.poll(self.now+timedelta(minutes=5),self.db)
            once.assert_called_once()
            once.call_args.args[4](once.call_args.args[3])
            self.assertEqual(send.call_args.kwargs["reply_to"],item["telegram_message"])
            self.assertIn("GREEN SIMULADO",send.call_args.args[0])
            self.assertNotIn("M5",send.call_args.args[0])
        with patch.object(m,"_pages",return_value=[row,dict(row,delivery_key=row["delivery_key"]+":result")]),patch.object(m,"_send_once") as once:
            m.poll(self.now+timedelta(minutes=5),self.db)
            once.assert_not_called()
