"""SQLite logger: trades, events, and periodic equity snapshots.

Everything goes to trades.db. After running for a while, inspect with:
    sqlite3 trades.db
    > SELECT * FROM trades ORDER BY ts DESC LIMIT 20;
"""
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

from config import CONFIG


SCHEMA = """
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    qty REAL,
    notional REAL,
    price REAL,
    order_id TEXT,
    reason TEXT,
    meta_json TEXT
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    kind TEXT NOT NULL,
    message TEXT,
    meta_json TEXT
);

CREATE TABLE IF NOT EXISTS equity_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    equity REAL NOT NULL,
    cash REAL NOT NULL
);
"""


class TradeLogger:
    def __init__(self, db_path: Path = CONFIG.db_path) -> None:
        self.conn = sqlite3.connect(db_path)
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def log_trade(self, symbol: str, side: str, *,
                  qty: Optional[float] = None,
                  notional: Optional[float] = None,
                  price: Optional[float] = None,
                  order_id: Optional[str] = None,
                  reason: Optional[str] = None,
                  **meta) -> None:
        self.conn.execute(
            "INSERT INTO trades (ts, symbol, side, qty, notional, price, order_id, reason, meta_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (datetime.utcnow().isoformat(), symbol, side, qty, notional, price,
             order_id, reason, json.dumps(meta) if meta else None),
        )
        self.conn.commit()

    def log_event(self, kind: str, message: str, **meta) -> None:
        self.conn.execute(
            "INSERT INTO events (ts, kind, message, meta_json) VALUES (?, ?, ?, ?)",
            (datetime.utcnow().isoformat(), kind, message, json.dumps(meta) if meta else None),
        )
        self.conn.commit()

    def snapshot_equity(self, equity: float, cash: float) -> None:
        self.conn.execute(
            "INSERT INTO equity_snapshots (ts, equity, cash) VALUES (?, ?, ?)",
            (datetime.utcnow().isoformat(), equity, cash),
        )
        self.conn.commit()
