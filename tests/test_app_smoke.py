"""Tests de fumée de l'UI Streamlit avec le framework AppTest.

Lance l'application réelle dans un environnement de test avec une base
SQLite temporaire (variable d'environnement TRADEVIZ_DB_PATH).
"""
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path

os.environ.setdefault("TRADEVIZ_DB_PATH", str(Path(tempfile.gettempdir()) / "tradeviz_smoke.db"))

import streamlit as st  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from tradeviz import engine  # noqa: E402
from tradeviz.storage import Storage  # noqa: E402

APP_PATH = str(Path(__file__).parent.parent / "app.py")
DB_PATH = os.environ["TRADEVIZ_DB_PATH"]


def fresh_app() -> AppTest:
    if Path(DB_PATH).exists():
        Path(DB_PATH).unlink()
    st.cache_resource.clear()
    at = AppTest.from_file(APP_PATH, default_timeout=60)
    at.run()
    return at


def seed_storage() -> Storage:
    storage = Storage(DB_PATH)
    return storage


class TestAppVide(unittest.TestCase):
    def test_application_sans_trade(self):
        at = fresh_app()
        self.assertEqual(len(at.exception), 0, msg=[str(e.value) for e in at.exception])
        # Aucun trade : messages informatifs présents, pas d'erreur de division par zéro
        infos = [m.value for m in at.info]
        self.assertTrue(any("filtres" in i or "trade" in i for i in infos))

    def test_soumission_nouveau_trade(self):
        at = fresh_app()
        at.checkbox(key="f_closed_toggle").set_value(True)
        at.run()  # active les champs de sortie (widget hors formulaire)
        at.text_input(key="f_asset").set_value("aapl")
        at.number_input(key="f_entry_price").set_value(100.0)
        at.number_input(key="f_stop_loss").set_value(90.0)
        at.number_input(key="f_take_profit").set_value(130.0)
        at.number_input(key="f_position_size").set_value(10.0)
        at.number_input(key="f_fees").set_value(2.0)
        at.number_input(key="f_exit_price").set_value(120.0)
        submit = [b for b in at.button if "Enregistrer le trade" in b.label][0]
        submit.click().run()
        self.assertEqual(len(at.exception), 0, msg=[str(e.value) for e in at.exception])
        storage = seed_storage()
        trades = storage.list_trades()
        self.assertEqual(len(trades), 1)
        self.assertEqual(trades[0]["asset"], "AAPL")
        enriched = engine.enrich_trade(trades[0])
        self.assertEqual(enriched["status"], engine.STATUS_WON)
        self.assertAlmostEqual(enriched["pnl_net"], 198.0)

    def test_soumission_trade_invalide(self):
        at = fresh_app()
        # Actif vide -> erreur de validation attendue, aucun trade créé
        submit = [b for b in at.button if "Enregistrer le trade" in b.label][0]
        submit.click().run()
        self.assertEqual(len(at.exception), 0, msg=[str(e.value) for e in at.exception])
        self.assertTrue(len(at.error) >= 1)
        self.assertEqual(seed_storage().list_trades(), [])


class TestAppAvecDonnees(unittest.TestCase):
    def setUp(self):
        if Path(DB_PATH).exists():
            Path(DB_PATH).unlink()
        st.cache_resource.clear()
        storage = seed_storage()
        storage.add_trade({
            "entry_date": "2025-01-05", "exit_date": "2025-01-10", "asset": "AAPL",
            "direction": engine.LONG, "strategy": "Tendance", "entry_price": 100.0,
            "stop_loss": 90.0, "take_profit": 130.0, "exit_price": 120.0,
            "position_size": 10.0, "fees": 5.0, "emotional_state": "Calme / Confident",
            "plan_respected": 1, "sl_respected": 1, "notes": None, "screenshot_url": None,
        })
        storage.add_trade({
            "entry_date": "2025-02-01", "exit_date": None, "asset": "BTC",
            "direction": engine.SHORT, "strategy": "Range", "entry_price": 60000.0,
            "stop_loss": 62000.0, "take_profit": None, "exit_price": None,
            "position_size": 0.1, "fees": 1.0, "emotional_state": "FOMO",
            "plan_respected": 0, "sl_respected": 1, "notes": None, "screenshot_url": None,
        })
        self.at = AppTest.from_file(APP_PATH, default_timeout=60)
        self.at.run()

    def test_application_avec_donnees(self):
        at = self.at
        self.assertEqual(len(at.exception), 0, msg=[str(e.value) for e in at.exception])
        # Au moins un dataframe (journal) et des graphiques Plotly (courbe d'équité)
        self.assertGreaterEqual(len(at.dataframe), 1)

    def test_cloture_trade_en_cours(self):
        at = self.at
        at.number_input(key="close_price").set_value(58000.0)
        button = [b for b in at.button if "Clôturer le trade" in b.label][0]
        button.click().run()
        self.assertEqual(len(at.exception), 0, msg=[str(e.value) for e in at.exception])
        trades = seed_storage().list_trades()
        btc = [t for t in trades if t["asset"] == "BTC"][0]
        self.assertEqual(btc["exit_price"], 58000.0)
        enriched = engine.enrich_trade(btc)
        # Short 60000 -> 58000, 0.1 unité : +200 € - 1 € de frais
        self.assertAlmostEqual(enriched["pnl_net"], 199.0)
        self.assertEqual(enriched["status"], engine.STATUS_WON)

    def test_mode_edition(self):
        at = self.at
        at.radio(key="form_mode").set_value("✏️ Modifier un trade").run()
        self.assertEqual(len(at.exception), 0, msg=[str(e.value) for e in at.exception])
        # Le premier trade de la liste est pré-chargé dans le formulaire
        self.assertEqual(at.text_input(key="f_asset").value, "BTC")


if __name__ == "__main__":
    unittest.main()
