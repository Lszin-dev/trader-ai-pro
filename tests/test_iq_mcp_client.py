"""Offline MCP tests; synthetic market data only."""
import unittest
import json
from iq_mcp_client import OfflineMCPClient, ScriptedTransport, MCPFixtureError
from iq_mcp_feed import SharedReadBudget, IQMarketDataError
from test_iq_mcp_feed import sample, NOW


def reply(i,result):
    return {"jsonrpc":"2.0","id":i,"result":result}


def setup_replies(names=None):
    if names is None:
        names=["list_assets","get_candles","get_limits","place_trade","list_balances"]
    return [reply(1,{"protocolVersion":"2025-11-25"}),None,
            reply(2,{"tools":[{"name":n} for n in names]})]


def assets(opened=True):
    return {"assets":[{"id":76,"name":"EUR/USD (OTC)","is_open":opened}]}


def structured(i,data):
    return reply(i,{"structuredContent":data})


class MCPClientTests(unittest.TestCase):
    def client(self, responses, budget=None):
        transport=ScriptedTransport(responses)
        return OfflineMCPClient("digital",transport,budget or SharedReadBudget()),transport

    def test_market_data_roundtrip(self):
        c,t=self.client(setup_replies()+[structured(3,assets()),structured(4,sample())])
        self.assertEqual(c.connect(),frozenset(("list_assets","get_candles","get_limits")))
        frame=c.get_market_candles("EUR/USD (OTC)",size=60,now=NOW)
        self.assertGreaterEqual(len(frame),30)
        self.assertEqual(frame.attrs["asset_id"],76)
        self.assertEqual(frame.attrs["source"],"iq_mcp_fixture")
        self.assertEqual(t.requests[-1]["params"],{"name":"get_candles","arguments":{"asset_id":76,"size":60,"count":100}})
        self.assertNotIn("id",t.requests[1])

    def test_trade_and_balance_blocked(self):
        c,t=self.client(setup_replies())
        c.connect()
        before=len(t.requests)
        for name in ("place_trade","list_balances","get_trade_history"):
            with self.assertRaises(MCPFixtureError):
                c._call(name,{})
        self.assertEqual(len(t.requests),before)

    def test_requires_connection(self):
        c,t=self.client([])
        with self.assertRaises(MCPFixtureError):
            c.get_market_candles("EUR/USD (OTC)",size=60,now=NOW)
        self.assertEqual(t.requests,[])

    def test_wrong_id(self):
        c,t=self.client([reply(999,{"protocolVersion":"2025-11-25"})])
        with self.assertRaises(MCPFixtureError):
            c.connect()
        self.assertFalse(c.ready)

    def test_wrong_version(self):
        c,t=self.client([reply(1,{"protocolVersion":"unknown"})])
        with self.assertRaises(MCPFixtureError):
            c.connect()
        self.assertFalse(c.ready)

    def test_missing_tools(self):
        c,t=self.client(setup_replies(["list_assets"]))
        with self.assertRaises(MCPFixtureError):
            c.connect()
        self.assertFalse(c.ready)

    def test_closed_market_no_candles(self):
        c,t=self.client(setup_replies()+[structured(3,assets(False))])
        c.connect()
        with self.assertRaises(IQMarketDataError):
            c.get_market_candles("EUR/USD (OTC)",size=60,now=NOW)
        self.assertEqual(len(t.requests),4)

    def test_transport_error_invalidates_session(self):
        c,t=self.client(setup_replies()+[TimeoutError("private response")])
        c.connect()
        with self.assertRaises(MCPFixtureError) as ctx:
            c.get_declared_limits()
        self.assertNotIn("private response",str(ctx.exception))
        self.assertFalse(c.ready)

    def test_tool_error_invalidates_session(self):
        c,t=self.client(setup_replies()+[reply(3,{"isError":True,"content":[]})])
        c.connect()
        with self.assertRaises(MCPFixtureError):
            c.get_declared_limits()
        self.assertFalse(c.ready)

    def test_text_json_payload(self):
        c,t=self.client(setup_replies()+[reply(3,{"content":[{"type":"text","text":json.dumps({"limit":60})}]})])
        c.connect()
        self.assertEqual(c.get_declared_limits(),{"limit":60})

    def test_shared_budget(self):
        budget=SharedReadBudget(limit=1)
        c,t=self.client(setup_replies()+[structured(3,{"limit":60})],budget)
        d,u=self.client(setup_replies(),budget)
        c.connect()
        d.connect()
        c.get_declared_limits()
        with self.assertRaises(IQMarketDataError):
            d.get_declared_limits()
        self.assertEqual(len(u.requests),3)

    def test_pagination(self):
        c,t=self.client(setup_replies()[:2]+[
            reply(2,{"tools":[{"name":"list_assets"}],"nextCursor":"next"}),
            reply(3,{"tools":[{"name":"get_candles"}]})])
        self.assertEqual(c.connect(),frozenset(("list_assets","get_candles")))

    def test_pagination_loop(self):
        c,t=self.client(setup_replies()[:2]+[
            reply(2,{"tools":[],"nextCursor":"repeat"}),
            reply(3,{"tools":[],"nextCursor":"repeat"})])
        with self.assertRaises(MCPFixtureError):
            c.connect()
        self.assertFalse(c.ready)

    def test_invalid_count_no_read(self):
        c,t=self.client(setup_replies())
        c.connect()
        with self.assertRaises(MCPFixtureError):
            c.get_market_candles("EUR/USD (OTC)",size=60,now=NOW,count=1001)
        self.assertEqual(len(t.requests),3)


if __name__=="__main__":
    unittest.main()
