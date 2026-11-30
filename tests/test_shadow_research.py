import unittest
from types import SimpleNamespace
from shadow_research import observe_profiles, register_profiles

class ShadowTests(unittest.TestCase):
    def test_two_observations_and_fresh_quote(self):
        states={}
        checks=dict.fromkeys(("ema_5m","price_5m","ema_1m","macd_1m","price_1m","rsi_1m","momentum_1m","candle_1m"),True)
        diagnostics={"CALL":{"score":80,"checks":checks,"metrics":{}}}
        first=observe_profiles(states,"FOREX:EURUSD",diagnostics,"2026-11-30T10:00Z",180,2)
        self.assertFalse(first["equilibrado"]["ready"])
        second=observe_profiles(states,"FOREX:EURUSD",diagnostics,"2026-11-30T10:02Z",180,2)
        self.assertTrue(second["equilibrado"]["ready"])
        captured=[]
        def recorder(rows):
            captured.extend(rows)
            return SimpleNamespace(data=rows)
        stale={"valid":True,"quote_timestamp":"2026-11-30T10:02:01Z"}
        self.assertEqual(register_profiles(states,"FOREX:EURUSD",second,diagnostics,"2026-11-30T10:02Z",stale,now="2026-11-30T10:03:05Z",recorder=recorder),[])
        self.assertEqual(captured,[])
        fresh={"valid":True,"quote_timestamp":"2026-11-30T10:03:01Z"}
        events=register_profiles(states,"FOREX:EURUSD",second,diagnostics,"2026-11-30T10:02Z",fresh,now="2026-11-30T10:03:05Z",recorder=recorder)
        self.assertEqual(len(events),2)
        self.assertEqual(len(captured),4)
        self.assertEqual({r["strategy_version"] for r in captured},{"experimental-balanced-v1","experimental-exploratory-v1"})
        third=observe_profiles(states,"FOREX:EURUSD",diagnostics,"2026-11-30T10:04Z",180,2)
        self.assertFalse(third["equilibrado"]["ready"])
