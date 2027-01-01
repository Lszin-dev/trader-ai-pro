import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock,patch
import os
import m1_demo as m
from expiry_lab import record_independent


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,24,13,0,5,tzinfo=timezone.utc)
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
        self.db.rpc.return_value.execute.return_value.data=[]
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

    def timing(self):
        checks=dict.fromkeys(("ema_1m","macd_1m","price_1m","rsi_1m","momentum_1m","candle_1m"),True)
        return dict(self.lab,strategy_version=m.TIMING,
                    features=dict(filter_checks=checks,baseline_profiles=["conservador"]))

    def test_each_model_once(self):
        events=[dict(self.event,profile=p) for p in m.VERSIONS]
        self.dispatch(events*2,[self.lab,self.timing()]*2)
        messages=[c.args[0] for c in self.send.call_args_list]
        self.assertEqual(len(messages),5)
        self.assertEqual(len({c.args[0]["delivery_key"] for c in self.insert.call_args_list}),5)
        for label in m.NAMES.values():
            self.assertEqual(sum(label in msg for msg in messages),1)
        self.assertEqual(sum(m.TAG in msg for msg in messages),4)
        for c in self.insert.call_args_list:
            self.assertEqual(len(c.args[0]["payload"]["sources"]),1)

    def test_timing_without_original_or_horizon(self):
        row=self.timing()
        row["features"]["baseline_profiles"]=["exploratorio"]
        self.dispatch([dict(self.event,profile="exploratorio")],[row])
        self.assertEqual(self.send.call_count,2)
        self.assertIn("Sinal M1 Timing",self.send.call_args_list[0].args[0])

    def test_invalid_lab_does_not_block_original(self):
        row=self.timing()
        row["features"]["filter_checks"]["macd_1m"]=False
        self.dispatch([self.event],[row,dict(self.lab,features={})])
        self.send.assert_called_once()
        self.assertIn("Sinal M1 Original",self.send.call_args.args[0])

    def test_cross_model_conflict_is_visible(self):
        self.dispatch([self.event],[dict(self.lab,direction="CALL")])
        self.assertEqual(self.send.call_count,2)
        for c in self.send.call_args_list:
            self.assertIn("direções opostas",c.args[0])

    def test_intra_model_conflict_blocked(self):
        self.dispatch([self.event,dict(self.event,direction="CALL")],[self.lab])
        self.send.assert_called_once()
        self.assertIn("Horizonte Independente",self.send.call_args.args[0])

    def test_slow_first_send_does_not_force_late_second(self):
        clock=Mock(side_effect=[self.now,self.now,self.now+timedelta(seconds=50)])
        self.dispatch([self.event],[self.lab],clock)
        self.send.assert_called_once()

    def test_failed_first_send_isolated(self):
        self.send.side_effect=[RuntimeError(),"sent"]
        result=self.dispatch([self.event],[self.lab])
        self.assertEqual(result[m.LAB],"sent")
        self.assertEqual(result["technical-v2.1"],"error")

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
        original,horizon=m.build([self.event],[self.lab],self.now)
        item=dict(original,sources=original["sources"]+horizon["sources"])  # legacy receipt
        lab=dict(self.lab,status="ACERTO")
        regular=dict(lab,strategy_version="technical-v2.1")
        self.assertIn("GREEN SIMULADO",m.result_text(original,[regular]))
        self.assertIsNone(m.result_text(horizon,[regular]))
        timing=m.build([self.event],[self.timing()],self.now)[1]
        self.assertIsNone(m.result_text(timing,[regular,lab]))
        self.assertIn("Sinal M1 Timing",m.result_text(timing,[dict(lab,strategy_version=m.TIMING)]))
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
        item=m.build([],[self.lab],self.now)[0]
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

    def test_lab_results_reply_to_correct_message_and_query_once(self):
        items=m.build([self.event],[self.lab,self.timing()],self.now)[1:]
        history=[]
        rows=[]
        for idx,item in enumerate(items,1):
            item["telegram_message"]={"message_id":idx,"chat_id":"-123"}
            history.append(dict(delivery_key="m1demo:"+item["reference"],state="sent",payload=item))
            rows.append(dict(self.lab,strategy_version=item["model"],status="ACERTO" if idx==1 else "ERRO"))
        cursor=self.db.table.return_value
        for method in ("select","eq","limit"):
            getattr(cursor,method).return_value=cursor
        cursor.execute.return_value.data=rows
        with patch.object(m,"_pages",return_value=history),patch.object(m,"_send_once") as once,patch.object(m,"send_text") as send,patch.object(m,"_pace"):
            m.poll(self.now+timedelta(minutes=5),self.db)
            self.db.table.assert_called_once_with("laboratorio_horizontes_v1")
            self.assertEqual(once.call_count,2)
            for idx,call in enumerate(once.call_args_list):
                self.assertEqual(call.args[1],history[idx]["delivery_key"]+":result")
                call.args[4](call.args[3])
                self.assertEqual(send.call_args.kwargs["reply_to"]["message_id"],idx+1)
                self.assertIn(("GREEN","RED")[idx],call.args[3])

    def test_benchmark_badges_only_on_top_two(self):
        items=m.build([dict(self.event,profile=p) for p in m.VERSIONS],
                      [self.lab,self.timing()],self.now)
        expected={m.LAB:("1º","22/31 (70,97%)"),m.TIMING:("2º","50/83 (60,24%)")}
        self.assertEqual(len(items),5)
        for item in items:
            text=m.message(item)
            version=item["model"]
            self.assertIn(item["reference"],text)
            self.assertEqual("Mais probabilidade de acerto" in text,version in expected)
            if version in expected:
                rank,rate=expected[version]
                for part in (rank,rate,"14 a 20/12","não prevê esta entrada",m.TAG,"CONTA DEMO"):
                    self.assertIn(part,text)

    def test_no_stale_or_ambiguous_badge(self):
        item=m.build([],[self.lab],self.now)[0]
        for entry in (m.BADGE_START-timedelta(minutes=1),m.BADGE_END):
            self.assertEqual(m.historical_badge(item,entry),"")
        mixed=dict(item,sources=item["sources"]*2)
        self.assertEqual(m.historical_badge(mixed,self.entry),"")

    def test_guard_preserves_other_models(self):
        self.db.rpc.return_value.execute.return_value.data=[m.LAB]
        result=self.dispatch([self.event],[self.lab])
        self.assertEqual(result[m.LAB],"paused_three_losses")
        self.send.assert_called_once()
        self.assertIn("M1 Original",self.send.call_args.args[0])

    def test_guard_offline_blocks_publication(self):
        self.db.rpc.return_value.execute.side_effect=RuntimeError()
        self.assertEqual(self.dispatch([self.event],[]),"guard_unavailable")
        self.send.assert_not_called()

    def test_buttons_only_when_ready(self):
        with patch.dict(m.m1_feedback.STATE,listener="ready"),patch.object(m,"_pace"),patch.object(m,"send_text",return_value="sent") as send:
            m.publish([self.event],[],lambda:self.now,self.db)
            ref=self.insert.call_args.args[0]["payload"]["reference"]
            self.assertEqual(send.call_args.kwargs["keyboard"],m.m1_feedback.keyboard(ref))
            self.assertIn("Após vencer",send.call_args.args[0])

    def test_transport_discrepancy_keeps_primary_result(self):
        item=m.build([],[self.lab],self.now)[0]
        ws={"state":"observed","rest_status":"ACERTO","ws_status":"ERRO"}
        row=dict(self.lab,status="ACERTO",features={"ws_settlement_v1":ws})
        text=m.result_text(item,[row])
        for part in ("DIVERGÊNCIA","WebSocket","GREEN SIMULADO","RED SIMULADO","IQ Option não verificada"):
            self.assertIn(part,text)
        ws["ws_status"]="ACERTO"
        self.assertIn("Concordância",m.result_text(item,[row]))
        ws["state"]="unavailable"
        self.assertIn("Sem comparação válida",m.result_text(item,[row]))

    def test_1159_signal_for_noon_uses_afternoon(self):
        now=self.now.replace(hour=14,minute=59)
        entry=now.replace(second=0)+timedelta(minutes=1)
        event=dict(self.event,event_at=now.isoformat(),entry_at=entry.isoformat())
        with patch.object(m,"can_schedule",return_value=True):
            self.dispatch([event],[],lambda:now)
        self.db.rpc.assert_called_once_with("m1_demo_shift_locks_v2",{"p_entry":entry.isoformat()})
        self.send.assert_called_once()

    def test_manual_feedback_never_changes_automatic_result(self):
        item=m.build([],[self.lab],self.now)[0]
        rows=[dict(self.lab,status="ACERTO")]
        with patch.dict(m.m1_feedback.STATE,listener="off"):
            self.assertTrue(m.automatic_results())
            for vote in ({},{"abc":{"choice":"RED"}},{"abc":{"choice":"NAO_ENTREI"}}):
                self.assertIn("velas • GREEN",m.result_text(dict(item,demo_replies=vote),rows).replace("🟢 ",""))

    def test_conflict_is_headline_both_directions_and_tie(self):
        item=m.build([],[self.lab],self.now)[0]
        for rest,ws in (("ERRO","ACERTO"),("ACERTO","ERRO"),("ACERTO","EMPATE")):
            row=dict(self.lab,status=rest,features={"ws_settlement_v1":{
                "state":"observed","rest_status":rest,"ws_status":ws}})
            msg=m.result_text(item,[row])
            self.assertTrue(msg.startswith("⚠️ DIVERGÊNCIA • RESULTADO INCONCLUSIVO"))
            self.assertIn(m.STATUS[rest],msg)
            self.assertIn(m.STATUS[ws],msg)
            self.assertEqual(row["status"],rest)

    def test_timing_diagnostic_is_labeled_and_strict(self):
        item=m.build([self.event],[],self.now)[0]
        row=dict(self.lab,strategy_version=item["model"],status="ERRO",entry_price=1.1,final_price=1.2)
        timing=dict(row,strategy_version=m.TIMING,features={"ws_settlement_v1":{
            "state":"observed","rest_status":"ERRO","ws_status":"ACERTO"}})
        self.assertIn("laboratório Timing",m.result_text(item,[row,timing]))
        for update in (dict(entry_price=None),dict(final_price=1.21),dict(status="ACERTO"),
                       dict(direction="CALL"),dict(expiration_minutes=5),dict(features=None),
                       dict(target_at=item["entry"]),dict(entry_at="bad")):
            msg=m.result_text(item,[row,dict(timing,**update)])
            self.assertIn("SOMENTE VELAS",msg)
            self.assertNotIn("GREEN SIMULADO",msg)
        self.assertIn("SOMENTE VELAS",m.result_text(item,[row,timing,timing]))

    def test_lab_outage_does_not_suppress_original(self):
        item=m.build([self.event],[],self.now)[0]
        row=dict(self.lab,strategy_version=item["model"],status="ERRO")
        cursor=Mock()
        for method in ("select","eq","limit"):
            getattr(cursor,method).return_value=cursor
        cursor.execute.return_value.data=[row]
        self.db.table.side_effect=[cursor,RuntimeError("unavailable")]
        with patch.object(m,"_send_once") as send:
            m._settle(self.db,dict(delivery_key="key",payload=item),self.now+timedelta(minutes=5),{})
            self.assertIn("RED SIMULADO",send.call_args.args[3])
            self.assertIn("SOMENTE VELAS",send.call_args.args[3])

    def feedback_case(self,rest,stream,*choices):
        item=m.build([],[self.lab],self.now)[0]
        item["demo_replies"]={f"secret-{i}":{"choice":c} for i,c in enumerate(choices)}
        row=dict(self.lab,status=rest,features={"ws_settlement_v1":{
            "state":"observed","rest_status":rest,"ws_status":stream}})
        msg=m.result_text(item,[row])
        self.assertEqual(row["status"],rest)
        self.assertNotIn("secret",msg)
        return msg

    def test_double_green_does_not_override_demo_red(self):
        msg=self.feedback_case("ACERTO","ACERTO","RED")
        self.assertTrue(msg.startswith("⚠️ DIVERGÊNCIA • DEMO INFORMADA: RED"))
        self.assertNotIn("🟢",msg)
        self.assertNotIn("Concordância",msg)

    def test_demo_green_on_candle_red(self):
        msg=self.feedback_case("ERRO","ACERTO","GREEN")
        self.assertTrue(msg.startswith("⚠️ DIVERGÊNCIA • DEMO INFORMADA: GREEN"))
        self.assertIn("velas • RED",msg)

    def test_feedback_conflict_and_no_vote(self):
        for choices in (("RED","GREEN","GREEN"),("INVALID",)):
            self.assertIn("DEMO INCONCLUSIVA",self.feedback_case("ERRO","ERRO",*choices))
        self.assertIn("Concordância interna",self.feedback_case("ERRO","ERRO","NAO_ENTREI"))

    def test_tie_and_duplicate_agreement(self):
        msg=self.feedback_case("EMPATE","EMPATE","EMPATE","NAO_ENTREI","EMPATE")
        self.assertTrue(msg.startswith("DEMO INFORMADA: EMPATE"))
        self.assertIn("IQ Option não verificada",msg)

    def test_latest_closed_bar(self):
        closed = self.entry-timedelta(minutes=1)
        opened = closed-timedelta(minutes=1)
        for zone in (timezone.utc, timezone(timedelta(hours=-3))):
            self.assertEqual(m.bar_state(opened.astimezone(zone), self.entry, closed), "latest")
        self.assertEqual(m.bar_state(opened-timedelta(minutes=1), self.entry, self.now), "lagged")

    def test_unsafe_bar_bounds(self):
        opened = self.entry-timedelta(minutes=2)
        from pandas import NaT
        for bad in (None, NaT, opened.isoformat(), opened.replace(tzinfo=None),
                    opened+timedelta(seconds=1), opened+timedelta(microseconds=1),
                    opened+timedelta(minutes=1)):
            self.assertEqual(m.bar_state(bad,self.entry,self.now),"unknown")
        self.assertEqual(m.bar_state(opened,self.entry,self.entry),"unknown")

    @patch.dict(os.environ, {"M1_DEMO_REQUIRE_LATEST_BAR":"true"})
    def test_block_before_claim(self):
        for bar,reason in ((None,"unknown"),(self.entry-timedelta(minutes=3),"lagged")):
            result=m.publish([self.event],[self.lab],lambda:self.now,self.db,self.send,bar_open=bar)
            self.assertEqual(result,"bar_"+reason)
            self.assertFalse(self.db.mock_calls)
            self.send.assert_not_called()

    def test_shadow_preserves_delivery(self):
        with patch.object(m,"_publish_one",return_value="sent") as send:
            result=m.publish([self.event],[],lambda:self.now,self.db,self.send,
                             bar_open=self.entry-timedelta(minutes=3))
            self.assertEqual(result,"sent")
            send.assert_called_once()

    @patch.dict(os.environ, {"M1_DEMO_REQUIRE_LATEST_BAR":"true"})
    def test_latest_still_checks_guard(self):
        with patch.object(m.m1_feedback,"guard",return_value=None):
            result=m.publish([self.event],[],lambda:self.now,self.db,self.send,
                             bar_open=self.entry-timedelta(minutes=2))
            self.assertEqual(result,"guard_unavailable")
            self.send.assert_not_called()
