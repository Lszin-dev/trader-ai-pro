"""Offline monitor tests. Synthetic data only."""
import unittest
from iq_mcp_client import ScriptedTransport
from iq_mcp_feed import SharedReadBudget, IQMarketDataError
from iq_mcp_monitor import OfflineMarketMonitor
from test_iq_mcp_client import setup_replies, structured
from test_iq_mcp_feed import NOW, sample


def listing(regular=True, otc=True, forex=False):
    if forex:
        return {"assets":[{"id":1,"name":"EUR/USD","is_open":True}]}
    return {"assets":[{"id":1861,"name":"EUR/USD","is_open":regular},
                      {"id":76,"name":"EUR/USD (OTC)","is_open":otc},
                      {"id":999,"name":"UNKNOWN","is_open":True}]}


def pair(start, assets):
    return [structured(start,assets),structured(start+1,sample(60)),
            structured(start+2,assets),structured(start+3,sample(300))]


def statuses(report):
    return {(r.market.product,r.market.name):r.status for r in report.results}


class MonitorTests(unittest.TestCase):
    def make(self,replies,**kwargs):
        t=ScriptedTransport(setup_replies()+replies)
        monitor=OfflineMarketMonitor({"digital":t},**kwargs)
        self.assertEqual(monitor.connect(),("digital",))
        return monitor,t

    def test_pair_only_for_open_market(self):
        data=listing(regular=False)
        m,t=self.make([structured(3,data)]+pair(4,data))
        r=m.scan(now=NOW)
        self.assertEqual(r.mode,"SIMULATION_ONLY")
        self.assertEqual(statuses(r),{("digital","EUR/USD"):"NOT_CONFIRMED_OPEN",
                          ("digital","EUR/USD (OTC)"):"PAIR_VALIDATED"})
        validated=r.results[1]
        self.assertEqual(validated.m1.attrs["asset_id"],76)
        self.assertEqual(validated.m5.attrs["candle_seconds"],300)
        self.assertEqual(len(t.requests),8)

    def test_round_robin(self):
        data=listing()
        m,t=self.make([structured(3,data)]+pair(4,data)+
                      [structured(8,data)]+pair(9,data),max_assets=1)
        first=m.scan(now=NOW)
        second=m.scan(now=NOW)
        self.assertEqual(statuses(first)[("digital","EUR/USD")],"PAIR_VALIDATED")
        self.assertEqual(statuses(first)[("digital","EUR/USD (OTC)")],"DEFERRED")
        self.assertEqual(statuses(second)[("digital","EUR/USD (OTC)")],"PAIR_VALIDATED")
        self.assertEqual(statuses(second)[("digital","EUR/USD")],"DEFERRED")

    def test_market_closes_between_timeframes(self):
        data=listing(regular=False)
        m,t=self.make([structured(3,data),structured(4,data),structured(5,sample()),
                       structured(6,listing(False,False))])
        r=m.scan(now=NOW)
        self.assertEqual(r.results[1].status,"DATA_UNAVAILABLE")
        self.assertIsNone(r.results[1].m1)
        self.assertIsNone(r.results[1].m5)

    def test_budget_exhaustion_blocks_pair(self):
        data=listing(regular=False)
        m,t=self.make([structured(3,data),structured(4,data)],budget=SharedReadBudget(limit=2))
        r=m.scan(now=NOW)
        self.assertEqual(r.results[1].status,"DATA_UNAVAILABLE")
        self.assertIsNone(r.results[1].m1)
        self.assertEqual(len(t.requests),5)

    def test_no_open_market_no_history_request(self):
        m,t=self.make([structured(3,listing(False,False))])
        r=m.scan(now=NOW)
        self.assertTrue(all(x.status=="NOT_CONFIRMED_OPEN" for x in r.results))
        self.assertEqual(len(t.requests),4)

    def test_discovery_failure_isolated_by_product(self):
        digital=ScriptedTransport(setup_replies()+[TimeoutError("private")])
        data=listing(forex=True)
        forex=ScriptedTransport(setup_replies()+[structured(3,data)]+pair(4,data))
        m=OfflineMarketMonitor({"digital":digital,"forex":forex})
        self.assertEqual(m.connect(),("digital","forex"))
        r=m.scan(now=NOW)
        self.assertEqual(r.discovery_unavailable,("digital",))
        self.assertEqual(statuses(r)[("forex","EUR/USD")],"PAIR_VALIDATED")
        self.assertEqual(statuses(r)[("digital","EUR/USD")],"DISCOVERY_UNAVAILABLE")

    def test_unknown_asset_not_eligible(self):
        m,t=self.make([structured(3,{"assets":[{"id":999,"name":"UNKNOWN","is_open":True}]})])
        r=m.scan(now=NOW)
        self.assertEqual(len(r.results),2)
        self.assertTrue(all(x.status=="NOT_CONFIRMED_OPEN" for x in r.results))

    def test_invalid_history_count_no_reads(self):
        m,t=self.make([])
        with self.assertRaises(IQMarketDataError):
            m.scan(now=NOW,count=1001)
        self.assertEqual(len(t.requests),3)

    def test_ambiguous_asset_not_eligible(self):
        data=listing(False,True)
        data["assets"].append(data["assets"][1].copy())
        m,t=self.make([structured(3,data)])
        r=m.scan(now=NOW)
        self.assertTrue(all(x.status=="NOT_CONFIRMED_OPEN" for x in r.results))

    def test_shared_budget_across_products(self):
        d=ScriptedTransport(setup_replies()+[structured(3,listing())])
        f=ScriptedTransport(setup_replies())
        m=OfflineMarketMonitor({"digital":d,"forex":f},budget=SharedReadBudget(limit=1))
        m.connect()
        r=m.scan(now=NOW)
        self.assertEqual(r.discovery_unavailable,("forex",))
        self.assertFalse(any(x.status=="PAIR_VALIDATED" for x in r.results))
        self.assertEqual(len(d.requests),4)
        self.assertEqual(len(f.requests),3)


if __name__=="__main__":
    unittest.main()
