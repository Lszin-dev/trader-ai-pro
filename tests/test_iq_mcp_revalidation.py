"""Synthetic candidate revalidation tests. No broker access."""
import unittest
from unittest.mock import patch

import pandas as pd

from iq_mcp_feed import fixture_market_data, market_for
from iq_mcp_monitor import ScanResult
from iq_mcp_revalidation import prepare_candidate, revalidate_candidate
from test_iq_mcp_feed import NOW, sample


LATER = NOW + pd.Timedelta(seconds=10)
OTC = "EUR/USD (OTC)"
REGULAR = "EUR/USD"


def frame(size, now, name=OTC):
    market=market_for("digital",name)
    assets=[{"id":market.asset_id,"name":name,"is_open":True}]
    result=fixture_market_data("digital",name,assets,sample(size=size,now=now),
                               size=size,now=now)
    result.attrs["cache_hit"]=False
    return result


def pair(now,name=OTC):
    return ScanResult(market_for("digital",name),"PAIR_VALIDATED",
                      frame(60,now,name),frame(300,now,name))


def proxy(candidate,now=LATER,offset=0):
    result=frame(1,now,candidate.market.name)
    delta=candidate.reference_price+offset-float(result.iloc[-1]["close"])
    result=result+delta
    result.attrs.update(frame(1,now,candidate.market.name).attrs)
    return result


class RevalidationTests(unittest.TestCase):
    def candidate(self):
        with patch("iq_mcp_revalidation.analyze_market",
                   return_value={"signal":"CALL","score":90}):
            c=prepare_candidate(pair(NOW),now=NOW)
        self.assertIsNotNone(c)
        return c

    def verify(self,c,p=None,s=None,now=LATER,direction="CALL",score=90):
        if p is None:
            p=pair(now)
        if s is None:
            s=proxy(c,now)
        with patch("iq_mcp_revalidation.analyze_market",
                   return_value={"signal":direction,"score":score}):
            return revalidate_candidate(c,p,s,now=now)

    def test_validated_is_simulation_only(self):
        c=self.candidate()
        result=self.verify(c)
        self.assertEqual(result.status,"SIMULATED_VALIDATION")
        self.assertEqual(result.mode,"SIMULATION_ONLY")
        self.assertFalse(result.settlement_verified)

    def test_low_score_no_candidate(self):
        with patch("iq_mcp_revalidation.analyze_market",
                   return_value={"signal":"CALL","score":81}):
            self.assertIsNone(prepare_candidate(pair(NOW),now=NOW))

    def test_no_direction_no_candidate(self):
        with patch("iq_mcp_revalidation.analyze_market",
                   return_value={"signal":"AGUARDAR","score":90}):
            self.assertIsNone(prepare_candidate(pair(NOW),now=NOW))

    def test_reversal_cancels(self):
        self.assertEqual(self.verify(self.candidate(),direction="PUT").reason,
                         "CONFLUENCE_LOST")

    def test_score_decline_cancels(self):
        self.assertEqual(self.verify(self.candidate(),score=81).reason,
                         "CONFLUENCE_LOST")

    def test_expiry_cancels(self):
        c=self.candidate()
        self.assertEqual(self.verify(c,now=NOW+pd.Timedelta(seconds=121)).reason,
                         "CANDIDATE_EXPIRED")

    def test_price_displacement_cancels(self):
        c=self.candidate()
        self.assertEqual(self.verify(c,s=proxy(c,offset=c.atr)).reason,"PRICE_MOVED")

    def test_market_mismatch_cancels(self):
        c=self.candidate()
        self.assertEqual(self.verify(c,p=pair(LATER,REGULAR)).reason,"MARKET_MISMATCH")

    def test_cached_second_cancels(self):
        c=self.candidate()
        s=proxy(c)
        s.attrs["cache_hit"]=True
        self.assertEqual(self.verify(c,s=s).reason,"FRESH_PROXY_REQUIRED")

    def test_stale_history_cancels(self):
        c=self.candidate()
        old=pair(NOW-pd.Timedelta(minutes=5))
        self.assertEqual(self.verify(c,p=old).reason,"DATA_INVALID")

    def test_incomplete_pair_cancels(self):
        c=self.candidate()
        self.assertEqual(self.verify(c,p=ScanResult(c.market,"DATA_UNAVAILABLE")).reason,
                         "DATA_INVALID")

    def test_stale_second_cancels(self):
        c=self.candidate()
        result=self.verify(c,s=proxy(c,NOW))
        self.assertEqual(result.status,"CANCELLED")


if __name__=="__main__":
    unittest.main()
