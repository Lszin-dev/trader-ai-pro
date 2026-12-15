import unittest
import pandas as pd
from expiry_lab import horizon_filter,make_lab_rows

class ExpiryLabTests(unittest.TestCase):
    def setUp(self):
        self.now=pd.Timestamp("2026-12-03T12:00:08Z")
        self.candle=pd.Timestamp("2026-12-03T11:59:00Z")
        self.event={"asset":"FOREX:EURUSD","direction":"CALL","profile":"conservador",
                    "event_at":"2026-12-03T12:00:05Z","entry_at":"2026-12-03T12:01:00Z"}
        self.detail={"score":86.9,"checks":{k:True for k in ("ema_1m","macd_1m","price_1m","rsi_1m","momentum_1m","candle_1m","trend_5m_consistent","ema_5m","macd_5m","price_5m")},
                     "metrics":{"trend_consistency_5m":100,"ema_gap_5m_atr":0.4}}

    def rows(self,events=None,now=None):
        return make_lab_rows("FOREX:EURUSD",events if events is not None else [self.event],
                             {"CALL":self.detail},self.candle,now if now is not None else self.now)

    def test_paired_distinct_horizons(self):
        rows=self.rows([self.event,dict(self.event,profile="equilibrado")])
        self.assertEqual([r["expiration_minutes"] for r in rows],[1,5])
        self.assertEqual(len(rows),2)
        self.assertTrue(all(r["eligible"] for r in rows))
        self.assertEqual(rows[0]["features"]["baseline_profiles"],["conservador","equilibrado"])

    def test_independent_rejection_keeps_baseline(self):
        self.detail["checks"]["candle_1m"]=False
        rows=self.rows()
        self.assertFalse(rows[0]["eligible"])
        self.assertTrue(rows[1]["eligible"])
        self.detail["checks"]["candle_1m"]=True
        self.detail["metrics"]["trend_consistency_5m"]=66.7
        rows=self.rows()
        self.assertTrue(rows[0]["eligible"])
        self.assertFalse(rows[1]["eligible"])

    def test_missing_metrics_fail_closed(self):
        self.assertFalse(horizon_filter(1,{})[0])
        self.assertFalse(horizon_filter(5,{"checks":self.detail["checks"]})[0])

    def test_late_or_conflicting_never_backfills(self):
        self.assertEqual(self.rows(now=pd.Timestamp("2026-12-03T12:00:55Z")),[])
        self.assertEqual(self.rows(now=pd.Timestamp("2026-12-03T12:01:01Z")),[])
        self.assertEqual(self.rows([self.event,dict(self.event,direction="PUT")]),[])

    def test_settlement_persists_diagnostics_without_reclassifying(self):
        from unittest.mock import MagicMock, patch
        from expiry_lab import run_lab_cycle
        from types import SimpleNamespace
        db=MagicMock()
        query=db.table.return_value
        row=self.rows()[0]
        row["features"]["extension_guard_v1"]={"state":"observed","eligible":True}
        original=dict(row["features"])
        query.select.return_value.eq.return_value.eq.return_value.eq.return_value.lte.return_value.order.return_value.limit.return_value.execute.return_value=SimpleNamespace(data=[row])
        result={"status":"ERRO","entry_price":1.10000,"final_price":1.09995,
                "evaluated_at":"2026-12-03T12:03:00Z"}
        frame=pd.DataFrame({"open":[1.1],"high":[1.1],"low":[1.1],"close":[1.1]},
                           index=pd.DatetimeIndex([self.candle]))
        with patch("expiry_lab.evaluate_trial",return_value=dict(result)), patch("expiry_lab.record_independent",return_value=0):
            run_lab_cycle("FOREX:EURUSD",frame,[],{},client=db,
                          now=pd.Timestamp("2026-12-03T12:03:00Z"),samples=())
        saved=query.update.call_args.args[0]
        self.assertEqual(saved["status"],result["status"])
        self.assertEqual(saved["entry_price"],result["entry_price"])
        self.assertEqual(saved["final_price"],result["final_price"])
        self.assertTrue(saved["features"]["price_sensitivity_v1"]["within_half_pip"])
        self.assertFalse(saved["features"]["price_sensitivity_v1"]["broker_verified"])
        self.assertEqual(saved["features"]["ws_settlement_v1"]["state"],"unavailable")
        self.assertEqual(row["features"],original)
