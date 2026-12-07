"""Synthetic fixtures only. No broker, network or account data."""
import unittest
import pandas as pd
from iq_mcp_feed import (
    IQMarketDataError, SharedReadBudget, market_for, fixture_market_data,
    closed_candles, require_open,
)

NOW = pd.Timestamp("2026-01-01T12:00:10Z")


def sample(size=60, count=35, now=NOW):
    start = now.floor(f"{size}s")
    rows = []
    for i in range(count, -1, -1):
        ts = start - pd.Timedelta(seconds=size*i)
        p = 1.1 + (count-i)*0.00001
        rows.append({"from": ts.isoformat(),
                     "to": (ts+pd.Timedelta(seconds=size)).isoformat(),
                     "open": p, "max": p+0.00002,
                     "min": p-0.00001, "close": p+0.00001})
    return {"candles": rows}


class IQFixtureTests(unittest.TestCase):
    def test_m1_m5_and_seconds(self):
        for size in (1,60,300):
            with self.subTest(size=size):
                frame = closed_candles(sample(size), size=size, now=NOW)
                self.assertGreaterEqual(len(frame),30)
                self.assertEqual(list(frame.columns),["open","high","low","close"])
                self.assertEqual(str(frame.index.tz),"UTC")
                self.assertLessEqual(frame.index[-1]+pd.Timedelta(seconds=size),
                                     NOW-pd.Timedelta(seconds=2))
                self.assertFalse(frame.attrs["settlement_verified"])

    def test_market_separation(self):
        self.assertEqual(market_for("digital","EUR/USD").asset_id,1861)
        self.assertEqual(market_for("digital","EUR/USD (OTC)").asset_id,76)
        self.assertEqual(market_for("forex","EUR/USD").asset_id,1)
        with self.assertRaises(IQMarketDataError):
            market_for("forex","EUR/USD (OTC)")
        frame=fixture_market_data("digital","EUR/USD (OTC)",
            [{"id":76,"name":"EUR/USD (OTC)","is_open":True}],
            sample(),size=60,now=NOW)
        self.assertEqual(frame.attrs["asset_id"],76)
        self.assertEqual(frame.attrs["source"],"iq_mcp_fixture")

    def test_market_closed_or_mismatched(self):
        market=market_for("digital","EUR/USD (OTC)")
        for rows in ([],[{"id":76,"name":"EUR/USD","is_open":True}],
                     [{"id":76,"name":market.name,"is_open":False}],
                     [{"id":76,"name":market.name,"is_open":1}],
                     [{"id":76,"name":market.name}]):
            with self.subTest(rows=rows), self.assertRaises(IQMarketDataError):
                require_open(market,rows)

    def test_duplicate(self):
        data=sample()
        data["candles"].append(data["candles"][0].copy())
        with self.assertRaises(IQMarketDataError):
            closed_candles(data,size=60,now=NOW)

    def test_gap(self):
        data=sample()
        del data["candles"][-3]
        with self.assertRaises(IQMarketDataError):
            closed_candles(data,size=60,now=NOW)

    def test_stale(self):
        with self.assertRaises(IQMarketDataError):
            closed_candles(sample(now=NOW-pd.Timedelta(minutes=5)),size=60,now=NOW)

    def test_incomplete_history(self):
        with self.assertRaises(IQMarketDataError):
            closed_candles(sample(count=5),size=60,now=NOW)

    def test_bad_price_or_timestamp(self):
        for key,value in (("max",0),("close",float("nan")),("open",True),
                          ("from","2026-01-01T11:25:00"),
                          ("to","2026-01-01T11:25:00Z")):
            data=sample()
            data["candles"][0][key]=value
            with self.subTest(key=key), self.assertRaises(IQMarketDataError):
                closed_candles(data,size=60,now=NOW)

    def test_future(self):
        data=sample(now=NOW+pd.Timedelta(minutes=1))
        with self.assertRaises(IQMarketDataError):
            closed_candles(data,size=60,now=NOW)

    def test_grace(self):
        now=NOW.floor("60s")+pd.Timedelta(seconds=1)
        frame=closed_candles(sample(now=now),size=60,now=now)
        self.assertEqual(frame.index[-1]+pd.Timedelta(seconds=60),
                         now.floor("60s")-pd.Timedelta(minutes=1))

    def test_budget_shared_and_rolling(self):
        t=[0]
        budget=SharedReadBudget(limit=2,clock=lambda:t[0])
        budget.reserve()
        t[0]=1
        budget.reserve()
        t[0]=59
        with self.assertRaises(IQMarketDataError):
            budget.reserve()
        t[0]=60
        budget.reserve()
        with self.assertRaises(IQMarketDataError):
            budget.reserve()


if __name__ == "__main__":
    unittest.main()
