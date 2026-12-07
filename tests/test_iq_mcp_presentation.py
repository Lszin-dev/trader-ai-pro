"""Presentation tests; synthetic reports only, no external delivery."""
import unittest
from copy import deepcopy
from unittest.mock import Mock
from iq_mcp_presentation import report_view, telegram_preview, render_lab, NOTICE
from iq_mcp_feed import IQMarketDataError
from test_iq_mcp_accuracy_lab import trial, report


class PresentationTests(unittest.TestCase):
    def test_empty_is_not_zero_accuracy(self):
        r=report([])
        view=report_view(r)
        self.assertEqual(view["rows"],[])
        self.assertEqual(view["real_accuracy"],"Não comprovada")
        self.assertIn("Sem amostra disponível",telegram_preview(r))

    def test_explicit_simulation_and_disabled_delivery(self):
        r=report([trial()])
        v=report_view(r)
        self.assertFalse(v["delivery_enabled"])
        self.assertIn(NOTICE,telegram_preview(r))
        self.assertIn("Envio desativado",telegram_preview(r))
        self.assertIn("não validados",telegram_preview(r))

    def test_groups_not_pooled(self):
        v=report_view(report([trial(),trial(expiry=5,final="1.0999")]))
        self.assertEqual([r["expiry"] for r in v["rows"]],["M1","M5"])
        self.assertEqual([r["accuracy"] for r in v["rows"]],["100.00%","0.00%"])
        self.assertTrue(all(r["sample"]=="Amostra insuficiente" for r in v["rows"]))

    def test_pending_not_counted_as_loss(self):
        v=report_view(report([trial(final=None)]))
        self.assertEqual(v["rows"][0]["accuracy"],"Sem amostra")
        self.assertEqual(v["rows"][0]["pending"],1)

    def test_non_simulated_reports_rejected(self):
        r=report([trial()])
        for key,value in (("mode","LIVE"),("broker_verified",True),("promotion_allowed",True)):
            invalid=deepcopy(r)
            invalid[key]=value
            with self.assertRaises(IQMarketDataError):
                report_view(invalid)

    def test_bad_counts_rejected(self):
        r=report([trial()])
        r["groups"][0]["metrics"]["green"]=2
        with self.assertRaises(IQMarketDataError):
            telegram_preview(r)

    def test_duplicate_group_rejected(self):
        r=report([trial()])
        r["groups"].append(deepcopy(r["groups"][0]))
        with self.assertRaises(IQMarketDataError):
            report_view(r)

    def test_standalone_renderer(self):
        st=Mock()
        render_lab(report([trial()]),st)
        st.warning.assert_called_once_with(NOTICE)
        st.dataframe.assert_called_once()
        st.code.assert_called_once()
        self.assertIn("SIMULAÇÃO",st.code.call_args.args[0])

    def test_maximum_groups_preview(self):
        rows=[trial(product=p,asset=a,profile=profile,expiry=e)
              for p,a in (("digital","EUR/USD"),("digital","EUR/USD (OTC)"),("forex","EUR/USD"))
              for profile in ("baseline-v1","strict-v1") for e in (1,5)]
        msg=telegram_preview(report(rows))
        self.assertLessEqual(len(msg),4000)
        self.assertEqual(msg.count("Taxa simulada:"),12)


if __name__=="__main__":
    unittest.main()
