import unittest
from experimental_profiles import select_profile

class ProfileTests(unittest.TestCase):
    def test_wait_without_valid_data(self):
        for profile in ("conservador", "equilibrado", "exploratorio"):
            self.assertEqual(select_profile({"signal":"AGUARDAR"},profile)["signal"],"AGUARDAR")

    def test_balanced_does_not_change_primary(self):
        checks = dict.fromkeys(("ema_5m","price_5m","ema_1m","macd_1m","price_1m","rsi_1m","momentum_1m","candle_1m"),True)
        checks.update({"macd_5m":False,"trend_5m_consistent":False})
        base={"signal":"AGUARDAR","direction_diagnostics":{"CALL":{"score":76.3,"checks":checks,"metrics":{}}}}
        self.assertEqual(select_profile(base,"conservador")["signal"],"AGUARDAR")
        self.assertEqual(select_profile(base,"equilibrado")["signal"],"CALL")
        self.assertEqual(base["signal"],"AGUARDAR")
        checks["ema_5m"]=False
        self.assertEqual(select_profile(base,"equilibrado")["signal"],"AGUARDAR")
        self.assertEqual(select_profile(base,"exploratorio")["signal"],"AGUARDAR")
