"""SQLite storage. Plain SQL with parameterised queries; one short-lived connection per call,
which keeps it safe to use from FastAPI worker threads and the MQTT callback thread."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    cart_id     TEXT NOT NULL,
    ts          TEXT NOT NULL,
    type        TEXT NOT NULL CHECK (type IN ('item_added', 'item_removed', 'behaviour')),
    item        TEXT,
    quantity    INTEGER,
    confidence  REAL,
    behaviour   TEXT,
    received_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_cart_ts ON events (cart_id, ts);
CREATE INDEX IF NOT EXISTS idx_events_type    ON events (type);

CREATE TABLE IF NOT EXISTS baskets (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    cart_id    TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_baskets_cart ON baskets (cart_id);

CREATE TABLE IF NOT EXISTS basket_items (
    basket_id INTEGER NOT NULL REFERENCES baskets (id) ON DELETE CASCADE,
    item      TEXT NOT NULL,
    quantity  INTEGER NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (basket_id, item)
);
CREATE INDEX IF NOT EXISTS idx_basket_items_item ON basket_items (item);
"""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    def __init__(self, path: str) -> None:
        self.path = str(path)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init(self) -> None:
        parent = Path(self.path).parent
        if str(parent) not in ("", "."):
            parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA)

    # ------------------------------------------------------------------ writes
    def add_event(self, cart_id, ts, type_, item=None, quantity=None, confidence=None, behaviour=None) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO events (cart_id, ts, type, item, quantity, confidence, behaviour, received_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (cart_id, ts, type_, item, quantity, confidence, behaviour, _utc_now()),
            )
            return int(cur.lastrowid)

    def add_checkout(self, cart_id: str, started_at: str, ended_at: str, items: dict[str, int]) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO baskets (cart_id, started_at, ended_at) VALUES (?, ?, ?)",
                (cart_id, started_at, ended_at),
            )
            basket_id = int(cur.lastrowid)
            conn.executemany(
                "INSERT INTO basket_items (basket_id, item, quantity) VALUES (?, ?, ?)",
                [(basket_id, item, qty) for item, qty in items.items()],
            )
            return basket_id

    # ------------------------------------------------------------------ reads
    def recent_events(self, limit: int = 50) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, cart_id, ts, type, item, quantity, confidence, behaviour "
                "FROM events ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def basket_sets(self) -> list[set[str]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT basket_id, item FROM basket_items ORDER BY basket_id").fetchall()
        baskets: dict[int, set[str]] = {}
        for row in rows:
            baskets.setdefault(row["basket_id"], set()).add(row["item"])
        return list(baskets.values())

    def top_items(self, limit: int = 10) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT item, SUM(quantity) AS total_quantity, COUNT(*) AS baskets "
                "FROM basket_items GROUP BY item ORDER BY total_quantity DESC, item LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def behaviour_counts(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT behaviour, COUNT(*) AS count FROM events "
                "WHERE type = 'behaviour' GROUP BY behaviour ORDER BY count DESC, behaviour"
            ).fetchall()
        return [dict(r) for r in rows]

    def summary(self) -> dict:
        with self._connect() as conn:
            events = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
            carts = conn.execute(
                "SELECT COUNT(*) FROM (SELECT cart_id FROM events UNION SELECT cart_id FROM baskets)"
            ).fetchone()[0]
            baskets = conn.execute("SELECT COUNT(*) FROM baskets").fetchone()[0]
            items_sold = conn.execute("SELECT COALESCE(SUM(quantity), 0) FROM basket_items").fetchone()[0]
        return {"events": events, "carts": carts, "baskets": baskets, "items_sold": items_sold}
