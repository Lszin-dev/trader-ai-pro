import unittest
from unittest.mock import Mock, patch
from datetime import timedelta
import calendar_admin_notices as admin
from calendar_health import describe
from iq_digital_sessions import load_schedule, stamp

class CalendarAdminTests(unittest.TestCase):
    def setUp(self):
        self.cal=load_schedule({"instrument":"EURUSD-op Digital",
            "valid_from":"2026-12-13T00:00:00-03:00",
            "valid_until":"2026-12-20T00:00:00-03:00",
            "windows":[["2026-12-18T00:00:00-03:00","2026-12-18T16:30:00-03:00"]]})
        self.last=self.cal[2][-1][1]
        self.env={"TELEGRAM_CALENDAR_ADMIN_ENABLED":"true","TELEGRAM_ADMIN_CHAT_ID":"123",
                  "TELEGRAM_CHAT_ID":"-456","TELEGRAM_BOT_TOKEN":"test"}
    def health(self,now):
        return {"digital":describe(self.cal,now),"forex":describe(self.cal,now)}
    def test_default_disabled_and_no_group_fallback(self):
        self.assertIsNone(admin.admin_destination({}))
        self.assertIsNone(admin.admin_destination(dict(self.env,TELEGRAM_ADMIN_CHAT_ID="")))
        self.assertIsNone(admin.admin_destination(dict(self.env,TELEGRAM_ADMIN_CHAT_ID="-456")))
        self.assertIsNone(admin.admin_destination(dict(self.env,TELEGRAM_CHAT_ID="123")))
        self.assertEqual(admin.admin_destination(self.env),("123","test"))
    def test_thresholds_and_stable_keys(self):
        for hours,stage in ((49,None),(48,"48h"),(47,"48h"),(24,"24h"),(1,"24h"),(0,"ended"),(-48,"ended")):
            now=self.last-timedelta(hours=hours)
            rows=admin.due_admin_notices(self.health(now),now)
            if stage is None:
                self.assertEqual(rows,[])
            else:
                self.assertEqual(len(rows),2)
                self.assertTrue(all(k.endswith(":"+stage) for k,m in rows))
                self.assertTrue(all("Nenhum sinal" in m for k,m in rows))
        a=self.last-timedelta(hours=48)
        b=a+timedelta(hours=1)
        self.assertEqual([k for k,m in admin.due_admin_notices(self.health(a),a)],
                         [k for k,m in admin.due_admin_notices(self.health(b),b)])
    def test_no_send_when_disabled(self):
        db=Mock()
        with patch.dict("os.environ",{},clear=True):
            admin.poll_calendar_admin(client=db)
        db.table.assert_not_called()
    def test_private_delivery_requires_matching_private_chat(self):
        http=Mock()
        http.post.return_value.status_code=200
        http.post.return_value.json.return_value={"ok":True,"result":{"chat":{"id":123,"type":"private"}}}
        self.assertEqual(admin.send_private_admin("notice",("123","test"),http),"sent")
        self.assertEqual(http.post.call_args.kwargs["json"]["chat_id"],"123")
        self.assertFalse(http.post.call_args.kwargs["allow_redirects"])
        http.post.return_value.json.return_value={"ok":True,"result":{"chat":{"id":456,"type":"private"}}}
        self.assertEqual(admin.send_private_admin("notice",("123","test"),http),"unconfirmed")
    def test_existing_durable_claim_blocks_delivery_after_restart(self):
        now=self.last-timedelta(hours=24)
        db=Mock()
        db.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value.data=[{"delivery_key":"existing"}]
        sender=Mock()
        with patch.dict("os.environ",self.env,clear=True), patch.object(admin,"_LAST_POLL",None), patch.object(admin,"_HANDLED",set()), patch.object(admin,"calendar_health",return_value=self.health(now)):
            admin.poll_calendar_admin(now,db,sender)
        sender.assert_not_called()
        db.table.return_value.upsert.assert_not_called()
    def test_unconfirmed_not_retried_in_process(self):
        now=self.last-timedelta(hours=48)
        db=Mock()
        db.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value.data=[]
        db.table.return_value.upsert.return_value.execute.return_value.data=[{"state":"attempted"}]
        sender=Mock(return_value="unconfirmed")
        with patch.dict("os.environ",self.env,clear=True), patch.object(admin,"_LAST_POLL",None), patch.object(admin,"_HANDLED",set()), patch.object(admin,"calendar_health",return_value=self.health(now)), patch.object(admin.time,"monotonic",side_effect=[100,161]):
            admin.poll_calendar_admin(now,db,sender)
            admin.poll_calendar_admin(now,db,sender)
        self.assertEqual(sender.call_count,2)
        self.assertEqual(db.table.return_value.upsert.call_count,2)
