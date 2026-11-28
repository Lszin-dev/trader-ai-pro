import unittest
from unittest.mock import Mock
from panel_stats import obter_estatisticas_painel, obter_pesquisa_painel

class PanelStatsTests(unittest.TestCase):
    def test_history_uses_aggregate_only(self):
        db=Mock()
        db.rpc.return_value.execute.return_value.data={"acertos":0,"erros":0,"empates":0,"pendentes":0,"total":0,"taxa":None}
        self.assertIsNone(obter_estatisticas_painel(1,True,db)["taxa"])
        db.rpc.assert_called_once_with("trader_historico_resumo",{"p_expiracao":1,"p_semanal":True})
        db.table.assert_not_called()

    def test_research_uses_aggregate_only(self):
        db=Mock()
        db.rpc.return_value.execute.return_value.data={"1":{"taxa":None},"5":{"taxa":None}}
        self.assertEqual(set(obter_pesquisa_painel(db)),{1,5})
        db.rpc.assert_called_once_with("trader_pesquisa_resumo",{})
        db.table.assert_not_called()

    def test_invalid_expiry(self):
        with self.assertRaises(ValueError):
            obter_estatisticas_painel(2)
