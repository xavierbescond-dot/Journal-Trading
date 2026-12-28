"""Tests d'intégration du stockage SQLite et de l'import/export CSV."""
import tempfile
import unittest
from pathlib import Path

from tradeviz import engine
from tradeviz.storage import Storage


def sample_trade(**overrides):
    data = {
        "entry_date": "2025-01-05",
        "exit_date": None,
        "asset": "AAPL",
        "direction": engine.LONG,
        "strategy": "Tendance",
        "entry_price": 100.0,
        "stop_loss": 90.0,
        "take_profit": 130.0,
        "exit_price": None,
        "position_size": 10.0,
        "fees": 2.5,
        "emotional_state": "Calme / Confident",
        "plan_respected": 1,
        "sl_respected": 1,
        "notes": "Test",
        "screenshot_url": None,
    }
    data.update(overrides)
    return data


class TestStorage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.storage = Storage(Path(self.tmp.name) / "test.db")

    def tearDown(self):
        self.tmp.cleanup()

    def test_parametres_par_defaut(self):
        self.assertEqual(self.storage.get_initial_capital(), 10000.0)
        self.assertEqual(self.storage.get_max_risk_pct(), 1.5)
        self.assertIn("Tendance", self.storage.get_strategies())

    def test_ajout_liste_modification_suppression(self):
        trade_id = self.storage.add_trade(sample_trade())
        trades = self.storage.list_trades()
        self.assertEqual(len(trades), 1)
        self.assertEqual(trades[0]["asset"], "AAPL")

        self.storage.update_trade(trade_id, sample_trade(asset="BTC", position_size=0.5))
        self.assertEqual(self.storage.get_trade(trade_id)["asset"], "BTC")

        self.storage.delete_trade(trade_id)
        self.assertEqual(self.storage.list_trades(), [])

    def test_cloture_trade(self):
        trade_id = self.storage.add_trade(sample_trade())
        self.storage.close_trade(trade_id, "2025-01-20", 120.0, fees=5.0)
        t = self.storage.get_trade(trade_id)
        self.assertEqual(t["exit_date"], "2025-01-20")
        self.assertEqual(t["exit_price"], 120.0)
        self.assertEqual(t["fees"], 5.0)
        enriched = engine.enrich_trade(t)
        self.assertEqual(enriched["status"], engine.STATUS_WON)
        self.assertAlmostEqual(enriched["pnl_net"], 195.0)

    def test_strategies_personnalisees(self):
        self.storage.add_strategy("Mon setup")
        self.storage.add_strategy("Mon setup")
        strategies = self.storage.get_strategies()
        self.assertEqual(strategies.count("Mon setup"), 1)

    def test_export_import_csv_roundtrip(self):
        self.storage.add_trade(sample_trade())
        self.storage.add_trade(sample_trade(asset="BTC", exit_date="2025-01-20", exit_price=60000.0,
                                            entry_price=55000.0, stop_loss=52000.0, position_size=0.1,
                                            direction=engine.SHORT))
        csv_content = self.storage.export_csv()

        other_tmp = tempfile.TemporaryDirectory()
        try:
            other = Storage(Path(other_tmp.name) / "other.db")
            count = other.import_csv(csv_content)
            self.assertEqual(count, 2)
            self.assertEqual(len(other.list_trades()), 2)
            assets = {t["asset"] for t in other.list_trades()}
            self.assertEqual(assets, {"AAPL", "BTC"})
        finally:
            other_tmp.cleanup()

    def test_import_csv_invalide(self):
        with self.assertRaises(ValueError):
            self.storage.import_csv("foo,bar\n1,2\n")

    def test_import_csv_lignes_incompletes_ignorees(self):
        count = self.storage.import_csv("asset,entry_date\n,2025-01-01\nAAPL,\n")
        self.assertEqual(count, 0)


if __name__ == "__main__":
    unittest.main()
