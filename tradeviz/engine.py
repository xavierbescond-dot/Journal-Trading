"""Moteur de calcul financier de Tradeviz.

Fonctions pures, sans dépendance à l'UI ni à la base de données,
faciles à tester unitairement.
"""
from __future__ import annotations

from typing import Any, Optional

LONG = "Long"
SHORT = "Short"
DIRECTIONS = [LONG, SHORT]

STATUS_OPEN = "En cours"
STATUS_WON = "Gagné"
STATUS_LOST = "Perdu"
STATUS_BE = "Break-Even"

EMOTIONAL_STATES = [
    "Calme / Confident",
    "FOMO",
    "Impatient",
    "Revanchard",
    "Hésitant",
]

DEFAULT_STRATEGIES = [
    "Tendance",
    "Range",
    "Breakout",
    "Pullback",
    "Retournement",
]


def initial_risk_eur(entry_price: float, stop_loss: float, position_size: float) -> float:
    """Risque initial en € : |prix d'entrée - SL| * taille de position."""
    return abs(entry_price - stop_loss) * position_size


def suggested_position_size(
    capital: float, max_risk_pct: float, entry_price: float, stop_loss: float
) -> float:
    """Taille de position qui risque exactement `max_risk_pct` % du capital.

    Retourne 0 si le capital est nul ou si le SL est au prix d'entrée
    (risque par unité nul -> division impossible).
    """
    risk_per_unit = abs(entry_price - stop_loss)
    if capital <= 0 or risk_per_unit <= 0:
        return 0.0
    return (capital * max_risk_pct / 100.0) / risk_per_unit


def pnl_pct_of_capital(pnl: float, capital: float) -> float:
    if capital <= 0:
        return 0.0
    return pnl / capital * 100.0


def risk_pct_of_capital(risk_eur: float, capital: float) -> float:
    if capital <= 0:
        return 0.0
    return risk_eur / capital * 100.0


def net_pnl(
    direction: str,
    entry_price: float,
    exit_price: float,
    position_size: float,
    fees: float,
) -> float:
    """P&L net en € après frais. Short : gain si le prix baisse."""
    if direction == SHORT:
        gross = (entry_price - exit_price) * position_size
    else:
        gross = (exit_price - entry_price) * position_size
    return gross - fees


def r_multiple(pnl: float, risk_eur: float) -> Optional[float]:
    """R-multiple réalisé = P&L net / risque initial. None si risque nul."""
    if risk_eur <= 0:
        return None
    return pnl / risk_eur


def trade_status(is_open: bool, pnl: Optional[float]) -> str:
    if is_open or pnl is None:
        return STATUS_OPEN
    if pnl > 0:
        return STATUS_WON
    if pnl < 0:
        return STATUS_LOST
    return STATUS_BE


def is_closed(trade: dict[str, Any]) -> bool:
    return trade.get("exit_price") is not None and trade.get("exit_date") not in (None, "")


def enrich_trade(trade: dict[str, Any]) -> dict[str, Any]:
    """ Retourne une copie du trade avec les métriques calculées."""
    t = dict(trade)
    t["risk_eur"] = initial_risk_eur(
        float(t["entry_price"]), float(t["stop_loss"]), float(t["position_size"])
    )
    if is_closed(t):
        pnl = net_pnl(
            t["direction"],
            float(t["entry_price"]),
            float(t["exit_price"]),
            float(t["position_size"]),
            float(t.get("fees") or 0.0),
        )
        t["pnl_net"] = pnl
        t["r_multiple"] = r_multiple(pnl, t["risk_eur"])
        t["status"] = trade_status(False, pnl)
    else:
        t["pnl_net"] = None
        t["r_multiple"] = None
        t["status"] = STATUS_OPEN
    return t


def enrich_trades(trades: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [enrich_trade(t) for t in trades]


def sort_closed_chronologically(trades: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Trie les trades clôturés par date de sortie puis par id."""
    closed = [t for t in trades if t.get("status") != STATUS_OPEN]
    return sorted(closed, key=lambda t: (str(t.get("exit_date") or ""), int(t.get("id") or 0)))


def equity_curve(trades: list[dict[str, Any]], initial_capital: float) -> list[dict[str, Any]]:
    """Points de la courbe d'équité, trade clôturé après trade clôturé."""
    points = [
        {
            "label": "Départ",
            "exit_date": "",
            "equity": initial_capital,
            "pnl_net": 0.0,
        }
    ]
    equity = initial_capital
    for i, t in enumerate(sort_closed_chronologically(trades), start=1):
        equity += float(t["pnl_net"])
        points.append(
            {
                "label": f"#{i} {t.get('asset', '')}",
                "exit_date": str(t.get("exit_date") or ""),
                "equity": equity,
                "pnl_net": float(t["pnl_net"]),
            }
        )
    return points


def max_drawdown_pct(equity_points: list[dict[str, Any]]) -> float:
    """Drawdown maximum en % depuis le plus haut de la courbe d'équité."""
    peak = None
    max_dd = 0.0
    for p in equity_points:
        equity = float(p["equity"])
        if peak is None or equity > peak:
            peak = equity
        if peak and peak > 0:
            dd = (peak - equity) / peak * 100.0
            if dd > max_dd:
                max_dd = dd
    return max_dd


def profit_factor(pnls: list[float]) -> float:
    """Profit factor = gains bruts / pertes brutes.

    0.0 si aucun trade, infini si uniquement des gains.
    """
    gross_profit = sum(p for p in pnls if p > 0)
    gross_loss = abs(sum(p for p in pnls if p < 0))
    if gross_loss == 0:
        return float("inf") if gross_profit > 0 else 0.0
    return gross_profit / gross_loss


def compute_kpis(closed_trades: list[dict[str, Any]], initial_capital: float) -> dict[str, Any]:
    """Cartes KPI du tableau de bord, à partir de trades enrichis et clôturés."""
    pnls = [float(t["pnl_net"]) for t in closed_trades]
    rs = [float(t["r_multiple"]) for t in closed_trades if t.get("r_multiple") is not None]
    n = len(closed_trades)
    wins = [p for p in pnls if p > 0]
    total_pnl = sum(pnls)
    curve = equity_curve(closed_trades, initial_capital)
    return {
        "n_trades": n,
        "total_pnl": total_pnl,
        "total_pnl_pct": pnl_pct_of_capital(total_pnl, initial_capital),
        "winrate": (len(wins) / n * 100.0) if n else 0.0,
        "avg_r": (sum(rs) / len(rs)) if rs else 0.0,
        "profit_factor": profit_factor(pnls),
        "expectancy_eur": (total_pnl / n) if n else 0.0,
        "expectancy_r": (sum(rs) / len(rs)) if rs else 0.0,
        "max_drawdown_pct": max_drawdown_pct(curve),
        "current_equity": initial_capital + total_pnl,
    }


def cost_of_indiscipline(closed_trades: list[dict[str, Any]]) -> float:
    """Somme des P&L des trades où le plan ou le SL n'a pas été respecté."""
    total = 0.0
    for t in closed_trades:
        plan_ok = bool(t.get("plan_respected"))
        sl_ok = bool(t.get("sl_respected"))
        if not plan_ok or not sl_ok:
            total += float(t["pnl_net"])
    return total


def stats_by_strategy(closed_trades: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Statistiques comparatives par stratégie."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for t in closed_trades:
        groups.setdefault(str(t.get("strategy") or "Sans stratégie"), []).append(t)
    stats = []
    for strategy, trades in sorted(groups.items()):
        pnls = [float(t["pnl_net"]) for t in trades]
        rs = [float(t["r_multiple"]) for t in trades if t.get("r_multiple") is not None]
        n = len(trades)
        wins = len([p for p in pnls if p > 0])
        stats.append(
            {
                "strategy": strategy,
                "n_trades": n,
                "winrate": wins / n * 100.0,
                "avg_r": (sum(rs) / len(rs)) if rs else 0.0,
                "profit_factor": profit_factor(pnls),
                "pnl_net": sum(pnls),
            }
        )
    return stats


def stats_by_emotion(closed_trades: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """P&L moyen et winrate par état émotionnel à l'entrée."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for t in closed_trades:
        groups.setdefault(str(t.get("emotional_state") or "Non renseigné"), []).append(t)
    stats = []
    for state, trades in sorted(groups.items()):
        pnls = [float(t["pnl_net"]) for t in trades]
        n = len(trades)
        wins = len([p for p in pnls if p > 0])
        stats.append(
            {
                "emotional_state": state,
                "n_trades": n,
                "winrate": wins / n * 100.0,
                "avg_pnl": sum(pnls) / n,
            }
        )
    return stats


def filter_trades(
    trades: list[dict[str, Any]],
    strategies: Optional[list[str]] = None,
    assets: Optional[list[str]] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Filtres globaux : stratégie, actif, période (date d'entrée, ISO)."""
    result = []
    for t in trades:
        if strategies and str(t.get("strategy") or "") not in strategies:
            continue
        if assets and str(t.get("asset") or "") not in assets:
            continue
        entry_date = str(t.get("entry_date") or "")
        if date_from and entry_date and entry_date < date_from:
            continue
        if date_to and entry_date and entry_date > date_to:
            continue
        result.append(t)
    return result
