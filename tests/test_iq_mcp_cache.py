"""Tests for the offline cache; no live market data or network."""
import unittest
import pandas as pd
from iq_mcp_client import OfflineMCPClient, ScriptedTransport, MCPFixtureError
from iq_mcp_feed import IQMarketDataError, SharedReadBudget
from test_iq_mcp_client import setup_replies, structured, assets
from test_iq_mcp_feed import NOW, sample


class CacheTests(unittest.TestCase):
    def client(self, replies, enabled=True):
        t=ScriptedTransport(setup_replies()+replies)
        c=OfflineMCPClient("digital",t,SharedReadBudget(),cache_enabled=enabled)
        c.connect()
        return c,t

    def fetch(self,c,now=NOW,size=60,count=100):
        return c.get_market_candles("EUR/USD (OTC)",size=size,now=now,count=count)

    def test_hit_still_checks_market(self):
        c,t=self.client([structured(3,assets()),structured(4,sample()),structured(5,assets())])
        a=self.fetch(c)
        b=self.fetch(c,NOW+pd.Timedelta(seconds=1))
        self.assertFalse(a.attrs["cache_hit"])
        self.assertTrue(b.attrs["cache_hit"])
        self.assertEqual(t.requests[-1]["params"]["name"],"list_assets")
        self.assertEqual(len(t.requests),6)

    def test_new_closed_boundary_requires_fetch(self):
        later=NOW+pd.Timedelta(minutes=1)
        c,t=self.client([structured(3,assets()),structured(4,sample()),structured(5,assets()),
                         structured(6,sample(now=later))])
        a=self.fetch(c)
        b=self.fetch(c,later)
        self.assertFalse(b.attrs["cache_hit"])
        self.assertEqual(b.index[-1]-a.index[-1],pd.Timedelta(minutes=1))

    def test_candle_forming_not_promoted(self):
        later=NOW+pd.Timedelta(minutes=1)
        c,t=self.client([structured(3,assets()),structured(4,sample()),structured(5,assets())])
        self.fetch(c)
        with self.assertRaises(MCPFixtureError):
            self.fetch(c,later)
        self.assertFalse(c.ready)

    def test_closed_market_blocks_hit(self):
        c,t=self.client([structured(3,assets()),structured(4,sample()),structured(5,assets(False))])
        self.fetch(c)
        with self.assertRaises(IQMarketDataError):
            self.fetch(c)
        self.assertEqual(t.requests[-1]["params"]["name"],"list_assets")

    def test_mutation_does_not_change_cache(self):
        c,t=self.client([structured(3,assets()),structured(4,sample()),structured(5,assets())])
        a=self.fetch(c)
        original=a.iloc[0]["close"]
        a.iloc[0,a.columns.get_loc("close")]=999.0
        b=self.fetch(c)
        self.assertEqual(b.iloc[0]["close"],original)

    def test_timeframe_isolation(self):
        c,t=self.client([structured(3,assets()),structured(4,sample()),structured(5,assets()),
                         structured(6,sample(size=300))])
        self.fetch(c)
        b=self.fetch(c,size=300)
        self.assertFalse(b.attrs["cache_hit"])
        self.assertEqual(b.attrs["candle_seconds"],300)

    def test_seconds_never_cached(self):
        c,t=self.client([structured(3,assets()),structured(4,sample(size=1)),structured(5,assets()),
                         structured(6,sample(size=1))])
        self.fetch(c,size=1)
        b=self.fetch(c,size=1)
        self.assertFalse(b.attrs["cache_hit"])

    def test_count_isolation(self):
        c,t=self.client([structured(3,assets()),structured(4,sample()),structured(5,assets()),
                         structured(6,sample())])
        self.fetch(c)
        b=self.fetch(c,count=90)
        self.assertFalse(b.attrs["cache_hit"])

    def test_disabled_by_default(self):
        c,t=self.client([structured(3,assets()),structured(4,sample()),structured(5,assets()),
                         structured(6,sample())],enabled=False)
        self.fetch(c)
        self.assertFalse(self.fetch(c).attrs["cache_hit"])

    def test_no_stale_fallback_after_error(self):
        c,t=self.client([structured(3,assets()),structured(4,sample()),TimeoutError("private")])
        self.fetch(c)
        with self.assertRaises(MCPFixtureError):
            self.fetch(c)
        self.assertFalse(c.ready)


if __name__=="__main__":
    unittest.main()
