"""Tradeviz - Application web locale de journal de trading (swing trading).

Lancement :
    streamlit run app.py
"""
from __future__ import annotations

import math
import os
from datetime import date
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from tradeviz import engine
from tradeviz.storage import Storage

DB_PATH = Path(os.environ.get("TRADEVIZ_DB_PATH", str(Path(__file__).parent / "tradeviz.db")))

st.set_page_config(
    page_title="Tradeviz — Journal de trading",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .stApp { background-color: #0e1117; }
    .kpi-card {
        background: #1a1d29; border: 1px solid #2b2f3a; border-radius: 10px;
        padding: 14px 18px; margin-bottom: 6px;
    }
    .kpi-label { color: #9aa4b2; font-size: 0.85rem; }
    .kpi-value { color: #f5f7fa; font-size: 1.45rem; font-weight: 700; }
    .kpi-positive { color: #26a69a; }
    .kpi-negative { color: #ef5350; }
    .risk-alert {
        background: #3b1216; border: 1px solid #ef5350; color: #ff8a80;
        padding: 12px 16px; border-radius: 8px; font-weight: 600;
    }
    .risk-ok {
        background: #10281f; border: 1px solid #26a69a; color: #80cbc4;
        padding: 12px 16px; border-radius: 8px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource
def get_storage() -> Storage:
    return Storage(DB_PATH)


def eur(value: float) -> str:
    return f"{value:,.2f} €".replace(",", "\u202f")


def pct(value: float) -> str:
    return f"{value:,.2f} %".replace(",", "\u202f")


def r_fmt(value) -> str:
    if value is None:
        return "n/a"
    return f"{value:+.2f}R"


def pf_display(value) -> str:
    if value is None or (isinstance(value, float) and math.isinf(value)):
        return "∞"
    return f"{value:.2f}"


def kpi_card(label: str, value: str, sentiment: str = "neutral") -> str:
    cls = {"positive": "kpi-positive", "negative": "kpi-negative"}.get(sentiment, "")
    return (
        f'<div class="kpi-card"><div class="kpi-label">{label}</div>'
        f'<div class="kpi-value {cls}">{value}</div></div>'
    )


def sentiment(value: float) -> str:
    if value > 0:
        return "positive"
    if value < 0:
        return "negative"
    return "neutral"


# ---------------------------------------------------------------------------
# Barre latérale : capital, risque, stratégies, filtres globaux
# ---------------------------------------------------------------------------

storage = get_storage()


def save_capital() -> None:
    storage.set_setting("initial_capital", str(st.session_state["sidebar_capital"]))


def save_max_risk() -> None:
    storage.set_setting("max_risk_pct", str(st.session_state["sidebar_risk"]))


st.sidebar.title("📈 Tradeviz")
st.sidebar.caption("Journal de trading — Swing Trading")

st.sidebar.header("Capital & risque")
st.sidebar.number_input(
    "Capital initial (€)",
    min_value=0.0,
    value=storage.get_initial_capital(),
    step=500.0,
    key="sidebar_capital",
    on_change=save_capital,
)
st.sidebar.number_input(
    "Risque max par trade (%)",
    min_value=0.01,
    max_value=100.0,
    value=storage.get_max_risk_pct(),
    step=0.1,
    key="sidebar_risk",
    on_change=save_max_risk,
)

all_trades = storage.list_trades()
all_enriched = engine.enrich_trades(all_trades)
all_closed = [t for t in all_enriched if t["status"] != engine.STATUS_OPEN]
capital_initial = storage.get_initial_capital()
max_risk_pct = storage.get_max_risk_pct()
current_capital = capital_initial + sum(t["pnl_net"] for t in all_closed)
st.sidebar.metric("Capital actuel", eur(current_capital))
st.sidebar.caption(f"{len(all_closed)} trade(s) clôturé(s) sur {len(all_trades)}")

st.sidebar.header("Stratégies")
strategies = storage.get_strategies()
new_strategy = st.sidebar.text_input("Nouvelle stratégie", key="sidebar_new_strategy")
if st.sidebar.button("➕ Ajouter la stratégie", key="sidebar_add_strategy"):
    if new_strategy.strip():
        storage.add_strategy(new_strategy.strip())
        st.rerun()
    else:
        st.sidebar.warning("Saisis un nom de stratégie.")

st.sidebar.header("Filtres globaux")
filter_strategies = st.sidebar.multiselect(
    "Stratégie", options=strategies, default=strategies, key="filter_strategies"
)
all_assets = sorted({str(t["asset"]) for t in all_trades})
filter_assets = st.sidebar.multiselect(
    "Actif", options=all_assets, default=all_assets, key="filter_assets"
)
entry_dates = sorted(str(t["entry_date"]) for t in all_trades if t.get("entry_date"))
date_from = date_to = None
if entry_dates:
    min_d = date.fromisoformat(entry_dates[0])
    max_d = date.fromisoformat(entry_dates[-1])
    period = st.sidebar.date_input(
        "Période (date d'entrée)",
        value=(min_d, max_d),
        min_value=min_d,
        max_value=max_d,
        key="filter_period",
    )
    if isinstance(period, (tuple, list)) and len(period) == 2:
        date_from = period[0].isoformat()
        date_to = period[1].isoformat()

filtered = engine.enrich_trades(
    engine.filter_trades(
        all_trades,
        strategies=filter_strategies,
        assets=filter_assets,
        date_from=date_from,
        date_to=date_to,
    )
)
filtered_closed = [t for t in filtered if t["status"] != engine.STATUS_OPEN]

# ---------------------------------------------------------------------------
# Onglets
# ---------------------------------------------------------------------------

tab_saisie, tab_dashboard, tab_journal = st.tabs(
    ["✍️ Saisie & Calculateur", "📊 Tableau de bord", "📒 Journal"]
)

# ---------------------------------------------------------------------------
# Onglet 1 : Saisie & Calculateur
# ---------------------------------------------------------------------------

with tab_saisie:
    st.header("Calculateur de taille de position")
    st.caption(
        f"Base de calcul : capital initial {eur(capital_initial)} — "
        f"risque max autorisé {pct(max_risk_pct)} par trade."
    )
    calc_col1, calc_col2, calc_col3, calc_col4 = st.columns(4)
    with calc_col1:
        st.number_input(
            "Prix d'entrée", min_value=0.0, value=0.0, format="%.4f", key="calc_entry_price"
        )
    with calc_col2:
        st.number_input(
            "Stop Loss initial", min_value=0.0, value=0.0, format="%.4f", key="calc_stop_loss"
        )
    with calc_col3:
        suggested_size = engine.suggested_position_size(
            capital_initial, max_risk_pct,
            st.session_state["calc_entry_price"], st.session_state["calc_stop_loss"],
        )
        st.number_input(
            "Taille de position (unités)",
            min_value=0.0,
            value=round(suggested_size, 4) if suggested_size else 0.0,
            format="%.4f",
            key="calc_position_size",
        )
    with calc_col4:
        st.markdown("&nbsp;")

        def reporter_calculateur() -> None:
            st.session_state["f_entry_price"] = st.session_state["calc_entry_price"]
            st.session_state["f_stop_loss"] = st.session_state["calc_stop_loss"]
            st.session_state["f_position_size"] = st.session_state["calc_position_size"]

        st.button("⬇️ Reporter dans le formulaire", key="report_calc", on_click=reporter_calculateur)

    calc_risk_eur = engine.initial_risk_eur(
        st.session_state["calc_entry_price"],
        st.session_state["calc_stop_loss"],
        st.session_state["calc_position_size"],
    )
    calc_risk_pct = engine.risk_pct_of_capital(calc_risk_eur, capital_initial)
    st.markdown(
        f"**Taille suggérée pour {pct(max_risk_pct)} de risque :** "
        f"{suggested_size:,.4f} unités".replace(",", "\u202f")
    )
    if calc_risk_eur <= 0:
        st.info("Renseigne un prix d'entrée, un stop loss et une taille pour voir le risque.")
    elif calc_risk_pct > max_risk_pct:
        st.markdown(
            f'<div class="risk-alert">⚠️ Risque de {eur(calc_risk_eur)} ({pct(calc_risk_pct)}) — '
            f"dépasse le seuil de {pct(max_risk_pct)} du capital.</div>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f'<div class="risk-ok">✅ Risque de {eur(calc_risk_eur)} ({pct(calc_risk_pct)}) — '
            "dans les limites du seuil défini.</div>",
            unsafe_allow_html=True,
        )

    st.divider()
    st.header("Formulaire de trade")
    mode = st.radio("Mode", ["🆕 Nouveau trade", "✏️ Modifier un trade"], horizontal=True, key="form_mode")

    strategies = storage.get_strategies()
    form_defaults = {
        "f_entry_date": date.today(),
        "f_exit_date": date.today(),
        "f_asset": "",
        "f_direction": engine.LONG,
        "f_strategy": strategies[0] if strategies else "Sans stratégie",
        "f_entry_price": 0.0,
        "f_stop_loss": 0.0,
        "f_take_profit": 0.0,
        "f_exit_price": 0.0,
        "f_position_size": 0.0,
        "f_fees": 0.0,
        "f_emotional_state": engine.EMOTIONAL_STATES[0],
        "f_plan_respected": True,
        "f_sl_respected": True,
        "f_notes": "",
        "f_screenshot_url": "",
        "f_closed_toggle": False,
    }
    for key, value in form_defaults.items():
        st.session_state.setdefault(key, value)
    if st.session_state["f_strategy"] not in strategies:
        st.session_state["f_strategy"] = strategies[0] if strategies else "Sans stratégie"

    editing_trade = None
    if mode == "✏️ Modifier un trade":
        options = {
            f"#{t['id']} — {t['asset']} — entrée {t['entry_date']} — {t['status']}": t["id"]
            for t in all_enriched
        }
        if not options:
            st.info("Aucun trade enregistré pour le moment.")
        else:
            choice = st.selectbox("Trade à modifier", options=list(options.keys()), key="edit_select")
            trade_id = options[choice]
            if st.session_state.get("_loaded_trade_id") != trade_id:
                t = storage.get_trade(trade_id)
                st.session_state["_loaded_trade_id"] = trade_id
                st.session_state["f_entry_date"] = date.fromisoformat(t["entry_date"])
                st.session_state["f_exit_date"] = (
                    date.fromisoformat(t["exit_date"]) if t.get("exit_date") else date.today()
                )
                st.session_state["f_closed_toggle"] = bool(t.get("exit_date"))
                st.session_state["f_asset"] = t["asset"]
                st.session_state["f_direction"] = t["direction"]
                st.session_state["f_strategy"] = (
                    t["strategy"] if t["strategy"] in strategies else strategies[0]
                )
                st.session_state["f_entry_price"] = t["entry_price"]
                st.session_state["f_stop_loss"] = t["stop_loss"]
                st.session_state["f_take_profit"] = t.get("take_profit") or 0.0
                st.session_state["f_exit_price"] = t.get("exit_price") or 0.0
                st.session_state["f_position_size"] = t["position_size"]
                st.session_state["f_fees"] = t.get("fees") or 0.0
                st.session_state["f_emotional_state"] = (
                    t.get("emotional_state") or engine.EMOTIONAL_STATES[0]
                )
                st.session_state["f_plan_respected"] = bool(t["plan_respected"])
                st.session_state["f_sl_respected"] = bool(t["sl_respected"])
                st.session_state["f_notes"] = t.get("notes") or ""
                st.session_state["f_screenshot_url"] = t.get("screenshot_url") or ""
            editing_trade = storage.get_trade(trade_id)
    else:
        st.session_state["_loaded_trade_id"] = None

    if mode == "🆕 Nouveau trade" or editing_trade is not None:
        # Hors du formulaire pour déclencher un re-render immédiat :
        # active/désactive les champs de date et prix de sortie.
        closed_toggle = st.checkbox("Trade clôturé", key="f_closed_toggle")
        with st.form("trade_form", clear_on_submit=(mode == "🆕 Nouveau trade")):
            st.subheader("Marché & prix")
            c1, c2, c3 = st.columns(3)
            with c1:
                st.date_input("Date d'entrée *", key="f_entry_date")
                st.text_input("Actif / Ticker * (ex: AAPL, EUR/USD, BTC)", key="f_asset")
                st.radio("Sens", engine.DIRECTIONS, horizontal=True, key="f_direction")
                st.selectbox("Stratégie / Setup *", options=strategies, key="f_strategy")
            with c2:
                st.date_input("Date de sortie", key="f_exit_date", disabled=not closed_toggle)
                st.number_input(
                    "Prix de sortie réel", min_value=0.0, format="%.4f",
                    key="f_exit_price", disabled=not closed_toggle,
                )
                st.number_input("Frais / commissions (€)", min_value=0.0, step=0.5, key="f_fees")
            with c3:
                st.number_input("Prix d'entrée *", min_value=0.0, format="%.4f", key="f_entry_price")
                st.number_input("Stop Loss initial *", min_value=0.0, format="%.4f", key="f_stop_loss")
                st.number_input("Take Profit visé", min_value=0.0, format="%.4f", key="f_take_profit")
                st.number_input("Taille de position * (unités)", min_value=0.0, format="%.4f", key="f_position_size")

            st.subheader("Psychologie & discipline (Edgewonk)")
            p1, p2, p3 = st.columns(3)
            with p1:
                st.selectbox(
                    "État émotionnel à l'entrée",
                    options=engine.EMOTIONAL_STATES,
                    key="f_emotional_state",
                )
            with p2:
                st.checkbox("Plan de trading respecté", key="f_plan_respected")
                st.checkbox("Stop Loss respecté", key="f_sl_respected")
            with p3:
                st.markdown("&nbsp;")

            st.text_area("Notes (analyse avant / après trade)", key="f_notes")
            st.text_input("Lien vers une capture (ex: lien TradingView)", key="f_screenshot_url")

            submitted = st.form_submit_button("💾 Enregistrer le trade", type="primary")

        if submitted:
            entry_date = st.session_state["f_entry_date"]
            exit_date = st.session_state["f_exit_date"]
            closed_toggle = st.session_state["f_closed_toggle"]
            asset = st.session_state["f_asset"]
            entry_price = st.session_state["f_entry_price"]
            stop_loss = st.session_state["f_stop_loss"]
            take_profit = st.session_state["f_take_profit"]
            exit_price = st.session_state["f_exit_price"]
            position_size = st.session_state["f_position_size"]
            errors = []
            if not asset.strip():
                errors.append("L'actif / ticker est obligatoire.")
            if entry_price <= 0 or stop_loss <= 0 or position_size <= 0:
                errors.append("Prix d'entrée, stop loss et taille de position doivent être > 0.")
            if exit_date < entry_date:
                errors.append("La date de sortie ne peut pas précéder la date d'entrée.")
            if closed_toggle and exit_price <= 0:
                errors.append("Un trade clôturé nécessite un prix de sortie réel > 0.")
            if errors:
                for e in errors:
                    st.error(e)
            else:
                data = {
                    "entry_date": entry_date.isoformat(),
                    "exit_date": exit_date.isoformat() if closed_toggle else None,
                    "asset": asset.strip().upper(),
                    "direction": st.session_state["f_direction"],
                    "strategy": st.session_state["f_strategy"],
                    "entry_price": entry_price,
                    "stop_loss": stop_loss,
                    "take_profit": take_profit if take_profit > 0 else None,
                    "exit_price": exit_price if closed_toggle else None,
                    "position_size": position_size,
                    "fees": st.session_state["f_fees"],
                    "emotional_state": st.session_state["f_emotional_state"],
                    "plan_respected": int(st.session_state["f_plan_respected"]),
                    "sl_respected": int(st.session_state["f_sl_respected"]),
                    "notes": st.session_state["f_notes"].strip() or None,
                    "screenshot_url": st.session_state["f_screenshot_url"].strip() or None,
                }
                storage.add_strategy(data["strategy"])
                if mode == "✏️ Modifier un trade" and editing_trade is not None:
                    storage.update_trade(editing_trade["id"], data)
                    st.success(f"Trade #{editing_trade['id']} mis à jour.")
                    st.session_state["_loaded_trade_id"] = None
                else:
                    new_id = storage.add_trade(data)
                    risk = engine.initial_risk_eur(entry_price, stop_loss, position_size)
                    st.success(f"Trade #{new_id} enregistré. Risque initial : {eur(risk)}.")
    else:
        st.info("Sélectionne un trade à modifier ou passe en mode « Nouveau trade ».")

# ---------------------------------------------------------------------------
# Onglet 2 : Tableau de bord
# ---------------------------------------------------------------------------

with tab_dashboard:
    st.header("Performance & Stratégies")
    if not filtered:
        st.info("Aucun trade ne correspond aux filtres. Modifie les filtres dans la barre latérale.")
    elif not filtered_closed:
        st.warning("Aucun trade clôturé dans la sélection. Les indicateurs restent à 0.")

    kpis = engine.compute_kpis(filtered_closed, capital_initial)
    cards = "".join(
        [
            kpi_card(
                "P&L Total",
                f"{eur(kpis['total_pnl'])}<br><span class='kpi-label'>({pct(kpis['total_pnl_pct'])})</span>",
                sentiment(kpis["total_pnl"]),
            ),
            kpi_card("Capital actuel", eur(kpis["current_equity"])),
            kpi_card("Winrate", pct(kpis["winrate"])),
            kpi_card("R multiple moyen", r_fmt(kpis["avg_r"])),
            kpi_card("Profit Factor", pf_display(kpis["profit_factor"])),
            kpi_card("Expectancy (€)", eur(kpis["expectancy_eur"]), sentiment(kpis["expectancy_eur"])),
            kpi_card("Expectancy (R)", r_fmt(kpis["expectancy_r"])),
            kpi_card(
                "Drawdown max", pct(kpis["max_drawdown_pct"]),
                "negative" if kpis["max_drawdown_pct"] > 0 else "neutral",
            ),
        ]
    )
    st.markdown(
        f"<div style='display:grid;grid-template-columns:repeat(4,1fr);gap:10px;'>{cards}</div>",
        unsafe_allow_html=True,
    )
    st.caption(f"Basé sur {kpis['n_trades']} trade(s) clôturé(s) dans la sélection filtrée.")

    st.subheader("Courbe d'équité")
    curve = engine.equity_curve(filtered_closed, capital_initial)
    fig_equity = go.Figure(
        go.Scatter(
            x=[p["label"] for p in curve],
            y=[p["equity"] for p in curve],
            mode="lines+markers",
            name="Capital",
            line={"color": "#26a69a"},
            hovertemplate="%{x}<br>Capital : %{y:,.2f} €<extra></extra>",
        )
    )
    fig_equity.update_layout(
        template="plotly_dark",
        height=380,
        margin={"l": 40, "r": 20, "t": 30, "b": 40},
        xaxis_title="Trade clôturé",
        yaxis_title="Capital (€)",
    )
    st.plotly_chart(fig_equity, width="stretch")

    st.subheader("Performance par stratégie")
    strategy_stats = engine.stats_by_strategy(filtered_closed)
    if strategy_stats:
        df_strategy = pd.DataFrame(strategy_stats)
        fig_strategy = go.Figure(
            go.Bar(
                x=df_strategy["strategy"],
                y=df_strategy["pnl_net"],
                marker_color=["#26a69a" if v >= 0 else "#ef5350" for v in df_strategy["pnl_net"]],
                name="P&L Net (€)",
            )
        )
        fig_strategy.update_layout(
            template="plotly_dark", height=340,
            xaxis_title="Stratégie", yaxis_title="P&L Net (€)",
        )
        st.plotly_chart(fig_strategy, width="stretch")
        st.dataframe(
            df_strategy.style.format({
                "winrate": pct,
                "avg_r": r_fmt,
                "profit_factor": pf_display,
                "pnl_net": eur,
            }),
            width="stretch",
            hide_index=True,
        )
    else:
        st.info("Pas encore de données : les graphiques par stratégie apparaîtront après la première clôture.")

    st.subheader("Audit psychologique & discipline")
    emotion_stats = engine.stats_by_emotion(filtered_closed)
    if emotion_stats:
        df_emo = pd.DataFrame(emotion_stats)
        fig_emo = make_subplots(
            cols=2, rows=1,
            subplot_titles=("P&L moyen par état émotionnel (€)", "Winrate par état émotionnel (%)"),
        )
        fig_emo.add_trace(
            go.Bar(
                x=df_emo["emotional_state"], y=df_emo["avg_pnl"],
                marker_color=["#26a69a" if v >= 0 else "#ef5350" for v in df_emo["avg_pnl"]],
                name="P&L moyen",
            ),
            row=1, col=1,
        )
        fig_emo.add_trace(
            go.Bar(x=df_emo["emotional_state"], y=df_emo["winrate"], marker_color="#42a5f5", name="Winrate"),
            row=1, col=2,
        )
        fig_emo.update_layout(template="plotly_dark", height=360, showlegend=False)
        st.plotly_chart(fig_emo, width="stretch")
    else:
        st.info("Pas encore de données psychologiques à analyser.")

    discipline_cost = engine.cost_of_indiscipline(filtered_closed)
    st.markdown(
        kpi_card(
            "Coût des erreurs de discipline (plan ou SL non respecté)",
            eur(discipline_cost),
            sentiment(discipline_cost),
        ),
        unsafe_allow_html=True,
    )

# ---------------------------------------------------------------------------
# Onglet 3 : Journal
# ---------------------------------------------------------------------------

with tab_journal:
    st.header("Journal détaillé")

    if not filtered:
        st.info("Aucun trade dans la sélection.")
    else:
        rows = []
        for t in filtered:
            rows.append(
                {
                    "ID": t["id"],
                    "Entrée": t["entry_date"],
                    "Sortie": t.get("exit_date") or "—",
                    "Actif": t["asset"],
                    "Sens": t["direction"],
                    "Stratégie": t["strategy"],
                    "Entrée €": t["entry_price"],
                    "SL €": t["stop_loss"],
                    "TP €": t.get("take_profit"),
                    "Sortie €": t.get("exit_price"),
                    "Taille": t["position_size"],
                    "Frais €": t.get("fees") or 0.0,
                    "Risque €": t["risk_eur"],
                    "P&L Net €": t["pnl_net"],
                    "R": t["r_multiple"],
                    "Statut": t["status"],
                    "Émotion": t.get("emotional_state"),
                    "Plan OK": "Oui" if t["plan_respected"] else "Non",
                    "SL OK": "Oui" if t["sl_respected"] else "Non",
                    "Notes": t.get("notes") or "",
                    "Capture": t.get("screenshot_url") or "",
                }
            )
        df = pd.DataFrame(rows)

        def color_row(row) -> list[str]:
            if row["Statut"] == engine.STATUS_WON:
                style = "background-color: rgba(38, 166, 154, 0.15); color: #80cbc4;"
            elif row["Statut"] == engine.STATUS_LOST:
                style = "background-color: rgba(239, 83, 80, 0.15); color: #ff8a80;"
            else:
                style = ""
            return [style] * len(row)

        st.dataframe(df.style.apply(color_row, axis=1), width="stretch", hide_index=True)

    st.divider()
    action_col1, action_col2 = st.columns(2)

    with action_col1:
        st.subheader("Clôturer un trade en cours")
        open_trades = [t for t in all_enriched if t["status"] == engine.STATUS_OPEN]
        if open_trades:
            open_options = {
                f"#{t['id']} — {t['asset']} — entrée {t['entry_date']}": t["id"] for t in open_trades
            }
            open_choice = st.selectbox(
                "Trade en cours", options=list(open_options.keys()), key="close_select"
            )
            c1, c2, c3 = st.columns(3)
            with c1:
                st.date_input("Date de sortie", value=date.today(), key="close_date")
            with c2:
                st.number_input(
                    "Prix de sortie réel", min_value=0.0, value=0.0, format="%.4f", key="close_price"
                )
            with c3:
                st.number_input("Frais additionnels (€)", min_value=0.0, value=0.0, key="close_fees")
            if st.button("🔒 Clôturer le trade", key="close_button"):
                trade_to_close = storage.get_trade(open_options[open_choice])
                close_date = st.session_state["close_date"]
                close_price = st.session_state["close_price"]
                if close_price <= 0:
                    st.error("Le prix de sortie doit être > 0.")
                elif close_date < date.fromisoformat(trade_to_close["entry_date"]):
                    st.error("La date de sortie ne peut pas précéder la date d'entrée.")
                else:
                    storage.close_trade(
                        trade_to_close["id"],
                        close_date.isoformat(),
                        close_price,
                        fees=(trade_to_close.get("fees") or 0.0) + st.session_state["close_fees"],
                    )
                    st.success(f"Trade #{trade_to_close['id']} clôturé.")
                    st.rerun()
        else:
            st.info("Aucun trade en cours.")

    with action_col2:
        st.subheader("Supprimer un trade")
        if all_trades:
            delete_options = {
                f"#{t['id']} — {t['asset']} — entrée {t['entry_date']}": t["id"] for t in all_enriched
            }
            delete_choice = st.selectbox(
                "Trade à supprimer", options=list(delete_options.keys()), key="delete_select"
            )
            confirm = st.checkbox("Je confirme la suppression définitive", key="delete_confirm")
            if st.button("🗑️ Supprimer", key="delete_button", disabled=not confirm):
                storage.delete_trade(delete_options[delete_choice])
                st.success(f"Trade #{delete_options[delete_choice]} supprimé.")
                st.rerun()
        else:
            st.info("Aucun trade à supprimer.")

    st.divider()
    st.subheader("Import / Export CSV")
    export_col1, export_col2 = st.columns(2)
    with export_col1:
        st.download_button(
            "⬇️ Exporter la base complète (CSV)",
            data=storage.export_csv(),
            file_name=f"tradeviz_export_{date.today().isoformat()}.csv",
            mime="text/csv",
        )
    with export_col2:
        uploaded = st.file_uploader("Importer un fichier CSV", type=["csv"], key="csv_import")
        if uploaded is not None:
            try:
                content = uploaded.getvalue().decode("utf-8-sig")
                if st.button("✅ Importer les trades", key="import_button"):
                    count = storage.import_csv(content)
                    st.success(f"{count} trade(s) importé(s).")
                    st.rerun()
            except (ValueError, UnicodeDecodeError) as exc:
                st.error(f"Import impossible : {exc}")
