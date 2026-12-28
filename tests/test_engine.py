"""Tests unitaires du moteur de calcul financier."""
import math
import unittest

from tradeviz import engine


def make_trade(**overrides):
    trade = {
        "id": 1,
        "entry_date": "2025-01-05",
        "exit_date": "2025-01-10",
        "asset": "AAPL",
        "direction": engine.LONG,
        "strategy": "Tendance",
        "entry_price": 100.0,
        "stop_loss": 90.0,
        "take_profit": 130.0,
        "exit_price": 120.0,
        "position_size": 10.0,
        "fees": 5.0,
        "emotional_state": "Calme / Confident",
        "plan_respected": 1,
        "sl_respected": 1,
        "notes": None,
        "screenshot_url": None,
    }
    trade.update(overrides)
    return trade


class TestCalculateurs(unittest.TestCase):
    def test_risque_initial(self):
        self.assertAlmostEqual(engine.initial_risk_eur(100.0, 90.0, 10.0), 100.0)
        self.assertAlmostEqual(engine.initial_risk_eur(100.0, 110.0, 10.0), 100.0)

    def test_taille_suggeree(self):
        # 10 000 € * 1.5 % = 150 € de risque ; 10 € de risque par unité -> 15 unités
        size = engine.suggested_position_size(10000.0, 1.5, 100.0, 90.0)
        self.assertAlmostEqual(size, 15.0)

    def test_taille_suggeree_divisions_zero(self):
        self.assertEqual(engine.suggested_position_size(10000.0, 1.5, 100.0, 100.0), 0.0)
        self.assertEqual(engine.suggested_position_size(0.0, 1.5, 100.0, 90.0), 0.0)

    def test_pnl_long(self):
        pnl = engine.net_pnl(engine.LONG, 100.0, 120.0, 10.0, 5.0)
        self.assertAlmostEqual(pnl, 195.0)

    def test_pnl_short(self):
        # Short : gain si le prix baisse. 100 -> 80 avec 10 unités : +200 € - 5 € de frais
        pnl = engine.net_pnl(engine.SHORT, 100.0, 80.0, 10.0, 5.0)
        self.assertAlmostEqual(pnl, 195.0)
        pnl_loss = engine.net_pnl(engine.SHORT, 100.0, 120.0, 10.0, 5.0)
        self.assertAlmostEqual(pnl_loss, -205.0)

    def test_r_multiple(self):
        self.assertAlmostEqual(engine.r_multiple(195.0, 100.0), 1.95)
        self.assertIsNone(engine.r_multiple(195.0, 0.0))

    def test_statut(self):
        self.assertEqual(engine.trade_status(True, None), engine.STATUS_OPEN)
        self.assertEqual(engine.trade_status(False, 10.0), engine.STATUS_WON)
        self.assertEqual(engine.trade_status(False, -10.0), engine.STATUS_LOST)
        self.assertEqual(engine.trade_status(False, 0.0), engine.STATUS_BE)

    def test_enrich_trade_ouvert(self):
        t = engine.enrich_trade(make_trade(exit_date=None, exit_price=None))
        self.assertEqual(t["status"], engine.STATUS_OPEN)
        self.assertIsNone(t["pnl_net"])
        self.assertAlmostEqual(t["risk_eur"], 100.0)

    def test_enrich_trade_cloture(self):
        t = engine.enrich_trade(make_trade())
        self.assertEqual(t["status"], engine.STATUS_WON)
        self.assertAlmostEqual(t["pnl_net"], 195.0)
        self.assertAlmostEqual(t["r_multiple"], 1.95)


class TestIndicateurs(unittest.TestCase):
    def test_kpis_vide(self):
        kpis = engine.compute_kpis([], 10000.0)
        self.assertEqual(kpis["n_trades"], 0)
        self.assertEqual(kpis["total_pnl"], 0.0)
        self.assertEqual(kpis["winrate"], 0.0)
        self.assertEqual(kpis["avg_r"], 0.0)
        self.assertEqual(kpis["profit_factor"], 0.0)
        self.assertEqual(kpis["expectancy_eur"], 0.0)
        self.assertEqual(kpis["max_drawdown_pct"], 0.0)
        self.assertEqual(kpis["current_equity"], 10000.0)

    def test_kpis_avec_trades(self):
        trades = [
            engine.enrich_trade(make_trade(id=1, exit_price=120.0)),   # +195 €, risk 100
            engine.enrich_trade(make_trade(id=2, exit_price=80.0)),    # -205 € (perte + frais)
            engine.enrich_trade(make_trade(id=3, exit_price=100.0)),   # -5 € (frais seulement)
        ]
        kpis = engine.compute_kpis(trades, 10000.0)
        self.assertEqual(kpis["n_trades"], 3)
        self.assertAlmostEqual(kpis["total_pnl"], -15.0)
        self.assertAlmostEqual(kpis["winrate"], 100.0 / 3.0)
        self.assertAlmostEqual(kpis["expectancy_eur"], -5.0)
        # gains bruts = 195, pertes brutes = 205 + 5 = 210
        self.assertAlmostEqual(kpis["profit_factor"], 195.0 / 210.0)
        self.assertAlmostEqual(kpis["current_equity"], 9985.0)

    def test_profit_factor_infini(self):
        self.assertTrue(math.isinf(engine.profit_factor([100.0, 50.0])))
        self.assertEqual(engine.profit_factor([]), 0.0)
        self.assertEqual(engine.profit_factor([-10.0]), 0.0)

    def test_drawdown_max(self):
        curve = [
            {"equity": 10000.0},
            {"equity": 11000.0},
            {"equity": 10450.0},   # -5 % depuis le pic de 11000
            {"equity": 11200.0},
            {"equity": 10080.0},   # -10 % depuis le pic de 11200
        ]
        self.assertAlmostEqual(engine.max_drawdown_pct(curve), 10.0)

    def test_equity_curve_ordonnee_par_date_sortie(self):
        trades = [
            engine.enrich_trade(make_trade(id=1, exit_date="2025-01-20", exit_price=120.0)),
            engine.enrich_trade(make_trade(id=2, exit_date="2025-01-10", exit_price=120.0)),
        ]
        curve = engine.equity_curve(trades, 10000.0)
        self.assertEqual(len(curve), 3)
        self.assertEqual(curve[0]["label"], "Départ")
        self.assertEqual(curve[1]["exit_date"], "2025-01-10")
        self.assertAlmostEqual(curve[-1]["equity"], 10390.0)

    def test_cout_indiscipline(self):
        trades = [
            engine.enrich_trade(make_trade(id=1, exit_price=120.0, plan_respected=1, sl_respected=1)),
            engine.enrich_trade(make_trade(id=2, exit_price=80.0, plan_respected=0, sl_respected=1)),
            engine.enrich_trade(make_trade(id=3, exit_price=110.0, plan_respected=1, sl_respected=0)),
        ]
        # trade 1 exclu (discipline OK) ; trades 2 (-205) et 3 (+95) inclus
        self.assertAlmostEqual(engine.cost_of_indiscipline(trades), -110.0)

    def test_stats_par_strategye(self):
        trades = [
            engine.enrich_trade(make_trade(id=1, strategy="Tendance", exit_price=120.0)),
            engine.enrich_trade(make_trade(id=2, strategy="Range", exit_price=80.0)),
            engine.enrich_trade(make_trade(id=3, strategy="Tendance", exit_price=110.0)),
        ]
        stats = {s["strategy"]: s for s in engine.stats_by_strategy(trades)}
        self.assertEqual(stats["Tendance"]["n_trades"], 2)
        self.assertAlmostEqual(stats["Tendance"]["winrate"], 100.0)
        self.assertAlmostEqual(stats["Range"]["winrate"], 0.0)
        self.assertAlmostEqual(stats["Range"]["pnl_net"], -205.0)

    def test_stats_par_emotion(self):
        trades = [
            engine.enrich_trade(make_trade(id=1, emotional_state="FOMO", exit_price=80.0)),
            engine.enrich_trade(make_trade(id=2, emotional_state="FOMO", exit_price=120.0)),
        ]
        stats = {s["emotional_state"]: s for s in engine.stats_by_emotion(trades)}
        self.assertAlmostEqual(stats["FOMO"]["avg_pnl"], -5.0)
        self.assertAlmostEqual(stats["FOMO"]["winrate"], 50.0)

    def test_filtres(self):
        trades = [
            engine.enrich_trade(make_trade(id=1, strategy="Tendance", asset="AAPL", entry_date="2025-01-05")),
            engine.enrich_trade(make_trade(id=2, strategy="Range", asset="BTC", entry_date="2025-03-05")),
        ]
        self.assertEqual(len(engine.filter_trades(trades, strategies=["Range"])), 1)
        self.assertEqual(len(engine.filter_trades(trades, assets=["AAPL"])), 1)
        self.assertEqual(
            len(engine.filter_trades(trades, date_from="2025-02-01", date_to="2025-12-31")), 1
        )
        self.assertEqual(len(engine.filter_trades(trades)), 2)


if __name__ == "__main__":
    unittest.main()
