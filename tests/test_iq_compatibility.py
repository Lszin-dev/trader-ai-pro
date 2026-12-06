import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock
from iq_compatibility import summarize, read_comparisons


def row(m, original, reference):
    return dict(expiration_minutes=m, original_status=original, iq_status=reference,
                settlement_verified=False, sample_type="MANUAL_SELECTED",
                method_version="MID_EXACT_SECOND_V1")


class TestIQCompatibility(unittest.TestCase):
    def test_manual_sample(self):
        r = summarize([row(1,"ACERTO","ACERTO"), row(5,"ACERTO","ACERTO"), row(1,"ERRO","ACERTO")])
        self.assertEqual(r["all"]["total"], 3)
        self.assertEqual(r["all"]["agree"], 2)
        self.assertEqual(r["all"]["disagree"], 1)
        self.assertAlmostEqual(r["all"]["agreement"], 200/3)
        self.assertEqual(r[1]["agreement"], 50)
        self.assertEqual(r[5]["agreement"], 100)

    def test_empty_and_ties(self):
        self.assertIsNone(summarize([])["all"]["agreement"])
        r = summarize([row(1,"EMPATE","EMPATE")])
        self.assertEqual(r[1]["agreement"], 100)
        self.assertIsNone(r[5]["agreement"])

    def test_invalid_method_or_settlement(self):
        for changed in ({"settlement_verified": True}, {"sample_type":"PROSPECTIVE"}, {"iq_status":"PENDENTE"}):
            with self.assertRaises(ValueError):
                summarize([dict(row(1,"ERRO","ACERTO"), **changed)])

    def test_read_only_and_incomplete(self):
        client = MagicMock()
        query = client.table.return_value.select.return_value.limit.return_value
        query.execute.return_value = SimpleNamespace(data=[row(1,"ERRO","ACERTO")], count=1)
        self.assertEqual(read_comparisons(client)["all"]["disagree"], 1)
        client.table.assert_called_once_with("validacoes_iq_v1")
        client.table.return_value.insert.assert_not_called()
        client.table.return_value.update.assert_not_called()
        query.execute.return_value.count = 2
        with self.assertRaises(ValueError):
            read_comparisons(client)


if __name__ == "__main__":
    unittest.main()
