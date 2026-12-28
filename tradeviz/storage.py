"""Persistance des trades et des paramètres dans SQLite + import/export CSV."""
from __future__ import annotations

import csv
import io
import json
import sqlite3
from pathlib import Path
from typing import Any, Optional

from . import engine

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_date TEXT NOT NULL,
    exit_date TEXT,
    asset TEXT NOT NULL,
    direction TEXT NOT NULL,
    strategy TEXT NOT NULL,
    entry_price REAL NOT NULL,
    stop_loss REAL NOT NULL,
    take_profit REAL,
    exit_price REAL,
    position_size REAL NOT NULL,
    fees REAL NOT NULL DEFAULT 0,
    emotional_state TEXT,
    plan_respected INTEGER NOT NULL DEFAULT 1,
    sl_respected INTEGER NOT NULL DEFAULT 1,
    notes TEXT,
    screenshot_url TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

TRADE_COLUMNS = [
    "entry_date",
    "exit_date",
    "asset",
    "direction",
    "strategy",
    "entry_price",
    "stop_loss",
    "take_profit",
    "exit_price",
    "position_size",
    "fees",
    "emotional_state",
    "plan_respected",
    "sl_respected",
    "notes",
    "screenshot_url",
]

CSV_COLUMNS = ["id"] + TRADE_COLUMNS

DEFAULT_SETTINGS = {
    "initial_capital": "10000",
    "max_risk_pct": "1.5",
    "strategies": json.dumps(engine.DEFAULT_STRATEGIES, ensure_ascii=False),
}


class Storage:
    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA)
            for key, value in DEFAULT_SETTINGS.items():
                conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                    (key, value),
                )

    # ---------------- Paramètres ----------------

    def get_setting(self, key: str) -> str:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else DEFAULT_SETTINGS.get(key, "")

    def set_setting(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def get_initial_capital(self) -> float:
        try:
            return float(self.get_setting("initial_capital"))
        except ValueError:
            return float(DEFAULT_SETTINGS["initial_capital"])

    def get_max_risk_pct(self) -> float:
        try:
            return float(self.get_setting("max_risk_pct"))
        except ValueError:
            return float(DEFAULT_SETTINGS["max_risk_pct"])

    def get_strategies(self) -> list[str]:
        try:
            return list(json.loads(self.get_setting("strategies")))
        except (ValueError, TypeError):
            return list(engine.DEFAULT_STRATEGIES)

    def add_strategy(self, name: str) -> None:
        name = name.strip()
        if not name:
            return
        strategies = self.get_strategies()
        if name not in strategies:
            strategies.append(name)
            self.set_setting("strategies", json.dumps(strategies, ensure_ascii=False))

    # ---------------- Trades ----------------

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {key: row[key] for key in row.keys()}

    def list_trades(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM trades ORDER BY entry_date DESC, id DESC").fetchall()
        return [self._row_to_dict(r) for r in rows]

    def get_trade(self, trade_id: int) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM trades WHERE id = ?", (trade_id,)).fetchone()
        return self._row_to_dict(row) if row else None

    @staticmethod
    def _trade_params(data: dict[str, Any]) -> tuple:
        values = []
        for col in TRADE_COLUMNS:
            value = data.get(col)
            values.append(None if value == "" else value)
        return tuple(values)

    def add_trade(self, data: dict[str, Any]) -> int:
        cols = ", ".join(TRADE_COLUMNS)
        placeholders = ", ".join("?" for _ in TRADE_COLUMNS)
        with self._connect() as conn:
            cur = conn.execute(
                f"INSERT INTO trades ({cols}) VALUES ({placeholders})",
                self._trade_params(data),
            )
            return int(cur.lastrowid)

    def update_trade(self, trade_id: int, data: dict[str, Any]) -> None:
        assignments = ", ".join(f"{col} = ?" for col in TRADE_COLUMNS)
        with self._connect() as conn:
            conn.execute(
                f"UPDATE trades SET {assignments} WHERE id = ?",
                (*self._trade_params(data), trade_id),
            )

    def close_trade(self, trade_id: int, exit_date: str, exit_price: float, fees: Optional[float] = None) -> None:
        with self._connect() as conn:
            if fees is None:
                conn.execute(
                    "UPDATE trades SET exit_date = ?, exit_price = ? WHERE id = ?",
                    (exit_date, exit_price, trade_id),
                )
            else:
                conn.execute(
                    "UPDATE trades SET exit_date = ?, exit_price = ?, fees = ? WHERE id = ?",
                    (exit_date, exit_price, fees, trade_id),
                )

    def delete_trade(self, trade_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM trades WHERE id = ?", (trade_id,))

    # ---------------- CSV ----------------

    def export_csv(self, trades: Optional[list[dict[str, Any]]] = None) -> str:
        if trades is None:
            trades = self.list_trades()
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for t in trades:
            writer.writerow({col: t.get(col) for col in CSV_COLUMNS})
        return buffer.getvalue()

    @staticmethod
    def _to_float(value: Any) -> Optional[float]:
        if value in (None, ""):
            return None
        return float(str(value).replace(",", ".").replace("€", "").strip())

    @staticmethod
    def _to_bool(value: Any) -> bool:
        return str(value).strip().lower() in ("1", "true", "oui", "yes", "vrai")

    def import_csv(self, content: str) -> int:
        """Importe des trades depuis du CSV. Retourne le nombre de trades importés."""
        reader = csv.DictReader(io.StringIO(content))
        if reader.fieldnames is None or "asset" not in reader.fieldnames:
            raise ValueError("CSV invalide : la colonne 'asset' est obligatoire.")
        count = 0
        with self._connect() as conn:
            for row in reader:
                data: dict[str, Any] = {
                    "entry_date": (row.get("entry_date") or "").strip(),
                    "exit_date": (row.get("exit_date") or "").strip() or None,
                    "asset": (row.get("asset") or "").strip(),
                    "direction": (row.get("direction") or engine.LONG).strip(),
                    "strategy": (row.get("strategy") or "Sans stratégie").strip(),
                    "entry_price": self._to_float(row.get("entry_price")),
                    "stop_loss": self._to_float(row.get("stop_loss")),
                    "take_profit": self._to_float(row.get("take_profit")),
                    "exit_price": self._to_float(row.get("exit_price")),
                    "position_size": self._to_float(row.get("position_size")),
                    "fees": self._to_float(row.get("fees")) or 0.0,
                    "emotional_state": (row.get("emotional_state") or "").strip() or None,
                    "plan_respected": int(self._to_bool(row.get("plan_respected"))),
                    "sl_respected": int(self._to_bool(row.get("sl_respected"))),
                    "notes": (row.get("notes") or "").strip() or None,
                    "screenshot_url": (row.get("screenshot_url") or "").strip() or None,
                }
                if not data["asset"] or not data["entry_date"]:
                    continue
                if data["entry_price"] is None or data["stop_loss"] is None or data["position_size"] is None:
                    continue
                if data["direction"] not in engine.DIRECTIONS:
                    data["direction"] = engine.LONG
                self.add_strategy(data["strategy"])
                cols = ", ".join(TRADE_COLUMNS)
                placeholders = ", ".join("?" for _ in TRADE_COLUMNS)
                conn.execute(
                    f"INSERT INTO trades ({cols}) VALUES ({placeholders})",
                    self._trade_params(data),
                )
                count += 1
        return count
