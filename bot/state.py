import sqlite3
from datetime import datetime, timezone
from decimal import Decimal

SCHEMA = """
CREATE TABLE IF NOT EXISTS positions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    amount REAL NOT NULL,
    entry REAL NOT NULL,
    stop REAL NOT NULL,
    tp REAL NOT NULL,
    risk_quote REAL NOT NULL,
    client_id TEXT NOT NULL,
    stop_order_id TEXT,
    opened_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    exit_price REAL,
    pnl REAL,
    closed_at TEXT
);
CREATE TABLE IF NOT EXISTS daily (
    day TEXT PRIMARY KEY,
    realized REAL NOT NULL DEFAULT 0
);
"""


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


class State:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.commit()

    def open_positions(self):
        return self.db.execute(
            "SELECT * FROM positions WHERE status = 'open'"
        ).fetchall()

    def open_position(self, symbol: str):
        return self.db.execute(
            "SELECT * FROM positions WHERE status = 'open' AND symbol = ?",
            (symbol,),
        ).fetchone()

    def add_position(self, **kw) -> int:
        cur = self.db.execute(
            """INSERT INTO positions
               (symbol, amount, entry, stop, tp, risk_quote, client_id, opened_at)
               VALUES (:symbol, :amount, :entry, :stop, :tp, :risk_quote, :client_id, :opened_at)""",
            {**kw, "opened_at": datetime.now(timezone.utc).isoformat()},
        )
        self.db.commit()
        return cur.lastrowid

    def set_stop_order(self, pos_id: int, order_id: str) -> None:
        self.db.execute(
            "UPDATE positions SET stop_order_id = ? WHERE id = ?", (order_id, pos_id)
        )
        self.db.commit()

    def update_stop(self, pos_id: int, stop: float) -> None:
        self.db.execute("UPDATE positions SET stop = ? WHERE id = ?", (stop, pos_id))
        self.db.commit()

    def stop_order_id(self, pos_id: int):
        row = self.db.execute(
            "SELECT stop_order_id FROM positions WHERE id = ?", (pos_id,)
        ).fetchone()
        return row["stop_order_id"] if row else None

    def close_position(self, pos_id: int, exit_price: float) -> None:
        row = self.db.execute(
            "SELECT * FROM positions WHERE id = ?", (pos_id,)
        ).fetchone()
        pnl = (exit_price - row["entry"]) * row["amount"]
        self.db.execute(
            """UPDATE positions SET status='closed', exit_price=?, pnl=?,
               closed_at=? WHERE id=?""",
            (exit_price, pnl, datetime.now(timezone.utc).isoformat(), pos_id),
        )
        self.db.execute(
            "INSERT INTO daily (day, realized) VALUES (?, ?) "
            "ON CONFLICT(day) DO UPDATE SET realized = realized + ?",
            (_today(), pnl, pnl),
        )
        self.db.commit()

    def realized_today(self) -> Decimal:
        row = self.db.execute(
            "SELECT realized FROM daily WHERE day = ?", (_today(),)
        ).fetchone()
        return Decimal(str(row["realized"])) if row else Decimal("0")

    def close(self) -> None:
        self.db.close()