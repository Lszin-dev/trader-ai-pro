"""Offline worker-cycle regressions; never access external systems."""
import json
import unittest
from unittest.mock import patch

import pandas as pd
from iq_mcp_client import ScriptedTransport
from iq_mcp_feed import IQMarketDataError, SharedReadBudget
from iq_mcp_monitor import OfflineMarketMonitor
from iq_mcp_worker_shadow import observation_cycle
from test_iq_mcp_client import setup_replies, structured
from test_iq_mcp_feed import NOW
from test_iq_mcp_monitor import listing, pair


class WorkerShadowTests(unittest.TestCase):
    def make(self, replies, **kwargs):
        transport = ScriptedTransport(setup_replies() + replies)
        monitor = OfflineMarketMonitor({"digital": transport}, **kwargs)
        self.assertEqual(monitor.connect(), ("digital",))
        return monitor

    def test_complete_pair_readiness(self):
        assets = listing(regular=False)
        monitor = self.make([structured(3, assets)] + pair(4, assets))
        result = observation_cycle(monitor, now=NOW)
        self.assertEqual(result["mode"], "SIMULATION_ONLY")
        self.assertEqual(result["ready_count"], 1)
        row = result["markets"][1]
        self.assertEqual(row["asset_id"], 76)
        self.assertEqual(row["status"], "INDICATORS_READY")
        self.assertTrue(row["m1"]["indicators_complete"])
        self.assertTrue(row["m5"]["indicators_complete"])
        self.assertGreaterEqual(row["m1"]["closed_count"], 30)
        self.assertLessEqual(pd.Timestamp(row["m5"]["last_closed_at_utc"]), NOW)
        for flag in ("signals_enabled", "settlement_verified",
                     "live_transport_enabled", "delivery_enabled"):
            self.assertIs(result[flag], False)
        json.dumps(result, allow_nan=False)

    def test_closed_markets_no_readiness(self):
        monitor = self.make([structured(3, listing(False, False))])
        result = observation_cycle(monitor, now=NOW)
        self.assertEqual(result["ready_count"], 0)
        self.assertTrue(all(r["m1"] is None and r["m5"] is None
                            for r in result["markets"]))

    def test_budget_failure_no_partial_pair(self):
        assets = listing(regular=False)
        monitor = self.make([structured(3, assets), structured(4, assets)],
                            budget=SharedReadBudget(limit=2))
        result = observation_cycle(monitor, now=NOW)
        self.assertEqual(result["ready_count"], 0)
        self.assertEqual(result["markets"][1]["status"], "DATA_UNAVAILABLE")

    def test_invalid_indicators_discard_product(self):
        assets = listing()
        monitor = self.make([structured(3, assets)] + pair(4, assets) + pair(8, assets))
        from indicators import calculate_indicators
        calls = [0]
        def indicators(frame):
            calls[0] += 1
            data = calculate_indicators(frame)
            if calls[0] == 3:
                data["ATR"] = 0.0
            return data
        with patch("iq_mcp_worker_shadow.calculate_indicators", side_effect=indicators):
            result = observation_cycle(monitor, now=NOW)
        self.assertEqual(result["ready_count"], 0)
        self.assertEqual([r["status"] for r in result["markets"]],
                         ["PRODUCT_CYCLE_INVALID", "INDICATORS_UNAVAILABLE"])
        self.assertTrue(all(r["m1"] is None and r["m5"] is None
                            for r in result["markets"]))

    def test_arbitrary_monitor_rejected(self):
        with self.assertRaises(IQMarketDataError):
            observation_cycle(object(), now=NOW)


if __name__ == "__main__":
    unittest.main()
