$ErrorActionPreference = "Stop"
$root = "D:\trading-bot"
$utf8 = New-Object System.Text.UTF8Encoding($false)

function New-File($rel, $content) {
    $path = Join-Path $root $rel
    $dir = Split-Path $path -Parent
    if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
    [IO.File]::WriteAllText($path, $content, $utf8)
    Write-Host "  created $rel"
}

Write-Host "writing project files..."

New-File "requirements.txt" @'
ccxt>=4.4.0
pandas>=2.2
numpy>=1.26
python-dotenv>=1.0
requests>=2.32
'@

New-File ".gitignore" @'
.env
.venv/
__pycache__/
*.pyc
state.db
KILL
'@

New-File ".env.example" @'
# ---- credentials (create at testnet.binance.vision first) ----
BINANCE_KEY=
BINANCE_SECRET=
TESTNET=true
DRY_RUN=true

# ---- market ----
SYMBOL=BTC/USDT
TIMEFRAME=15m

# ---- sizing / risk ----
QUOTE_ALLOC=50
MAX_OPEN_POSITIONS=1
MAX_DAILY_LOSS_QUOTE=25
MAX_SPREAD_BPS=25
POLL_SECONDS=20

# ---- strategy ----
FAST_EMA=21
SLOW_EMA=55
TREND_EMA=200
ATR_PERIOD=14
ATR_STOP_MULT=1.5
ATR_TP_MULT=3.0
TRAIL_TRIGGER_R=1.0

# ---- ops ----
STATE_DB=state.db
KILL_FILE=KILL
TG_TOKEN=
TG_CHAT=
'@

New-File "Dockerfile" @'
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["python", "-m", "bot.main"]
'@

New-File "bot\__init__.py" ""

New-File "bot\config.py" @'
import os
from dataclasses import dataclass
from decimal import Decimal

from dotenv import load_dotenv

load_dotenv()


def _get(key: str, default: str | None = None) -> str:
    raw = os.environ.get(key, default)
    if raw is None or raw.strip() == "":
        raise RuntimeError(f"missing required env var: {key}")
    return raw.strip()


def _bool(key: str, default: bool) -> bool:
    raw = os.environ.get(key)
    if not raw:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _dec(key: str, default: str) -> Decimal:
    return Decimal(_get(key, default))


@dataclass(frozen=True)
class Config:
    api_key: str
    api_secret: str
    testnet: bool
    dry_run: bool
    symbol: str
    timeframe: str
    quote_alloc: Decimal
    max_open_positions: int
    max_daily_loss_quote: Decimal
    max_spread_bps: int
    poll_seconds: int
    fast_ema: int
    slow_ema: int
    trend_ema: int
    atr_period: int
    atr_stop_mult: Decimal
    atr_tp_mult: Decimal
    trail_trigger_r: Decimal
    state_db: str
    kill_file: str
    tg_token: str | None
    tg_chat: str | None

    @classmethod
    def load(cls) -> "Config":
        cfg = cls(
            api_key=_get("BINANCE_KEY"),
            api_secret=_get("BINANCE_SECRET"),
            testnet=_bool("TESTNET", True),
            dry_run=_bool("DRY_RUN", True),
            symbol=_get("SYMBOL", "BTC/USDT"),
            timeframe=_get("TIMEFRAME", "15m"),
            quote_alloc=_dec("QUOTE_ALLOC", "50"),
            max_open_positions=int(_get("MAX_OPEN_POSITIONS", "1")),
            max_daily_loss_quote=_dec("MAX_DAILY_LOSS_QUOTE", "25"),
            max_spread_bps=int(_get("MAX_SPREAD_BPS", "25")),
            poll_seconds=int(_get("POLL_SECONDS", "20")),
            fast_ema=int(_get("FAST_EMA", "21")),
            slow_ema=int(_get("SLOW_EMA", "55")),
            trend_ema=int(_get("TREND_EMA", "200")),
            atr_period=int(_get("ATR_PERIOD", "14")),
            atr_stop_mult=_dec("ATR_STOP_MULT", "1.5"),
            atr_tp_mult=_dec("ATR_TP_MULT", "3.0"),
            trail_trigger_r=_dec("TRAIL_TRIGGER_R", "1.0"),
            state_db=_get("STATE_DB", "state.db"),
            kill_file=_get("KILL_FILE", "KILL"),
            tg_token=os.environ.get("TG_TOKEN") or None,
            tg_chat=os.environ.get("TG_CHAT") or None,
        )
        if cfg.fast_ema >= cfg.slow_ema:
            raise ValueError("FAST_EMA must be < SLOW_EMA")
        if cfg.slow_ema >= cfg.trend_ema:
            raise ValueError("SLOW_EMA must be < TREND_EMA")
        return cfg
'@

New-File "bot\exchange.py" @'
import ccxt


def build(cfg) -> ccxt.binance:
    ex = ccxt.binance(
        {
            "apiKey": cfg.api_key,
            "secret": cfg.api_secret,
            "enableRateLimit": True,
            "options": {
                "defaultType": "spot",
                "adjustForTimeDifference": True,
                "recvWindow": 10000,
            },
        }
    )
    if cfg.testnet:
        ex.set_sandbox_mode(True)
    ex.load_markets()
    return ex


def round_amount(ex: ccxt.Exchange, symbol: str, raw: float) -> float:
    return float(ex.amount_to_precision(symbol, raw))


def round_price(ex: ccxt.Exchange, symbol: str, raw: float) -> float:
    return float(ex.price_to_precision(symbol, raw))


def check_tradable(ex: ccxt.Exchange, symbol: str, quote_alloc) -> None:
    market = ex.market(symbol)
    if not market.get("spot") or not market.get("active"):
        raise RuntimeError(f"{symbol} is not an active spot market")
    min_notional = float(market["limits"]["cost"]["min"] or 0)
    if float(quote_alloc) < min_notional * 1.05:
        raise RuntimeError(
            f"QUOTE_ALLOC {quote_alloc} below min notional {min_notional} for {symbol}"
        )
'@

New-File "bot\state.py" @'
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
'@

New-File "bot\risk.py" @'
from dataclasses import dataclass

from .state import State


@dataclass
class RiskDecision:
    ok: bool
    reason: str = ""


class RiskManager:
    def __init__(self, cfg, state: State):
        self.cfg = cfg
        self.state = state

    def check_entry(self, ex, symbol: str, price: float) -> RiskDecision:
        if len(self.state.open_positions()) >= self.cfg.max_open_positions:
            return RiskDecision(False, "max open positions reached")

        if self.state.realized_today() <= -self.cfg.max_daily_loss_quote:
            return RiskDecision(False, "daily loss limit hit")

        book = ex.fetch_order_book(symbol, limit=5)
        bid, ask = book["bids"][0][0], book["asks"][0][0]
        spread_bps = (ask - bid) / ((ask + bid) / 2) * 10_000
        if spread_bps > self.cfg.max_spread_bps:
            return RiskDecision(False, f"spread too wide ({spread_bps:.1f} bps)")

        return RiskDecision(True)

    def size(self, ex, symbol: str, price: float, stop: float) -> float:
        from .exchange import round_amount

        raw = float(self.cfg.quote_alloc) / price
        amount = round_amount(ex, symbol, raw)
        if amount <= 0:
            return 0.0
        cost = amount * price
        min_cost = float(ex.market(symbol)["limits"]["cost"]["min"] or 0)
        if cost < min_cost:
            return 0.0
        return amount
'@

New-File "bot\strategy.py" @'
import pandas as pd

COLUMNS = ["ts", "open", "high", "low", "close", "volume"]


def build_frame(ohlcv: list, cfg) -> pd.DataFrame:
    df = pd.DataFrame(ohlcv, columns=COLUMNS)
    df["ema_fast"] = df.close.ewm(span=cfg.fast_ema, adjust=False).mean()
    df["ema_slow"] = df.close.ewm(span=cfg.slow_ema, adjust=False).mean()
    df["ema_trend"] = df.close.ewm(span=cfg.trend_ema, adjust=False).mean()

    prev_close = df.close.shift()
    tr = pd.concat(
        [
            df.high - df.low,
            (df.high - prev_close).abs(),
            (df.low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    df["atr"] = tr.ewm(alpha=1 / cfg.atr_period, adjust=False).mean()

    crossed_up = (df.ema_fast > df.ema_slow) & (df.ema_fast.shift() <= df.ema_slow.shift())
    df["long_signal"] = crossed_up & (df.close > df.ema_trend)
    df["exit_signal"] = df.ema_fast < df.ema_slow
    return df


def last_closed(df: pd.DataFrame) -> pd.Series:
    return df.iloc[-2]
'@

New-File "bot\notify.py" @'
import logging

import requests

log = logging.getLogger("notify")


class Notifier:
    def __init__(self, token, chat):
        self.token = token
        self.chat = chat

    def send(self, text: str) -> None:
        log.info(text)
        if not (self.token and self.chat):
            return
        try:
            requests.post(
                f"https://api.telegram.org/bot{self.token}/sendMessage",
                json={"chat_id": self.chat, "text": text[:4000]},
                timeout=10,
            )
        except requests.RequestException as exc:
            log.warning("telegram failed: %s", exc)
'@

New-File "bot\executor.py" @'
import time

from .exchange import round_price


class Executor:
    def __init__(self, cfg, ex, state, notify):
        self.cfg = cfg
        self.ex = ex
        self.state = state
        self.notify = notify

    def enter(self, symbol: str, price: float, amount: float, stop: float, tp: float):
        client_id = f"bot{int(time.time() * 1000)}"
        risk_quote = (price - stop) * amount

        if self.cfg.dry_run:
            pos_id = self.state.add_position(
                symbol=symbol, amount=amount, entry=price, stop=stop, tp=tp,
                risk_quote=risk_quote, client_id=client_id,
            )
            self.notify.send(f"[DRY] BUY {symbol} {amount} @ {price:.2f} stop {stop:.2f}")
            return pos_id

        order = self.ex.create_order(
            symbol, "market", "buy", amount, params={"newClientOrderId": client_id}
        )
        fill = float(order.get("average") or order.get("price") or price)
        pos_id = self.state.add_position(
            symbol=symbol, amount=amount, entry=fill, stop=stop, tp=tp,
            risk_quote=risk_quote, client_id=client_id,
        )
        self._place_stop(pos_id, symbol, amount, stop)
        self.notify.send(f"BUY {symbol} {amount} @ {fill:.2f} stop {stop:.2f}")
        return pos_id

    def _place_stop(self, pos_id: int, symbol: str, amount: float, stop: float) -> None:
        try:
            limit = round_price(self.ex, symbol, stop * 0.999)
            order = self.ex.create_order(
                symbol, "stop_loss_limit", "sell", amount,
                price=limit, params={"stopPrice": round_price(self.ex, symbol, stop)},
            )
            self.state.set_stop_order(pos_id, order["id"])
        except Exception as exc:
            self.notify.send(f"WARN: protective stop not placed ({exc})")

    def move_stop(self, pos_id: int, symbol: str, amount: float, new_stop: float):
        old_order = self.state.stop_order_id(pos_id)
        self.state.update_stop(pos_id, new_stop)
        if self.cfg.dry_run or not old_order:
            return
        try:
            self.ex.cancel_order(old_order, symbol)
        except Exception:
            pass
        self._place_stop(pos_id, symbol, amount, new_stop)

    def exit(self, pos_id: int, symbol: str, amount: float, price: float, reason: str):
        old_order = self.state.stop_order_id(pos_id)
        fill = price
        if not self.cfg.dry_run:
            if old_order:
                try:
                    self.ex.cancel_order(old_order, symbol)
                except Exception:
                    pass
            order = self.ex.create_order(symbol, "market", "sell", amount)
            fill = float(order.get("average") or order.get("price") or price)
        self.state.close_position(pos_id, fill)
        self.notify.send(f"SELL {symbol} {amount} @ {fill:.2f} ({reason})")
'@

New-File "bot\main.py" @'
import logging
import os
import signal
import time

from .config import Config
from .exchange import build, check_tradable, round_price
from .executor import Executor
from .notify import Notifier
from .risk import RiskManager
from .state import State
from .strategy import build_frame, last_closed

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
log = logging.getLogger("main")
_running = True


def _stop(signum, frame):
    global _running
    _running = False
    log.info("shutdown requested")


def manage_open(cfg, ex, state, executor, pos, price, atr):
    entry, stop, amount = pos["entry"], pos["stop"], pos["amount"]
    risk = entry - stop

    if price <= stop:
        executor.exit(pos["id"], cfg.symbol, amount, price, "stop hit")
        return
    if price >= pos["tp"]:
        executor.exit(pos["id"], cfg.symbol, amount, price, "take profit")
        return

    if risk > 0 and price - entry >= risk * float(cfg.trail_trigger_r):
        candidate = max(stop, price - atr * float(cfg.atr_stop_mult))
        if candidate > stop * 1.0005:
            executor.move_stop(
                pos["id"], cfg.symbol, amount,
                round_price(ex, cfg.symbol, candidate),
            )
            log.info("stop trailed to %.2f", candidate)


def run():
    cfg = Config.load()
    state = State(cfg.state_db)
    ex = build(cfg)
    check_tradable(ex, cfg.symbol, cfg.quote_alloc)
    notify = Notifier(cfg.tg_token, cfg.tg_chat)
    risk = RiskManager(cfg, state)
    executor = Executor(cfg, ex, state, notify)

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    notify.send(
        f"bot started | {cfg.symbol} {cfg.timeframe} | "
        f"testnet={cfg.testnet} dry_run={cfg.dry_run}"
    )

    while _running:
        try:
            if os.path.exists(cfg.kill_file):
                log.info("kill file present, sleeping")
                time.sleep(cfg.poll_seconds)
                continue

            ohlcv = ex.fetch_ohlcv(cfg.symbol, cfg.timeframe, limit=cfg.trend_ema + 50)
            df = build_frame(ohlcv, cfg)
            row = last_closed(df)
            price = float(ex.fetch_ticker(cfg.symbol)["last"])
            atr = float(row["atr"])

            pos = state.open_position(cfg.symbol)
            if pos:
                manage_open(cfg, ex, state, executor, pos, price, atr)
                if row["exit_signal"]:
                    executor.exit(pos["id"], cfg.symbol, pos["amount"], price, "signal exit")
            elif bool(row["long_signal"]) and atr > 0:
                decision = risk.check_entry(ex, cfg.symbol, price)
                if not decision.ok:
                    log.info("entry blocked: %s", decision.reason)
                else:
                    stop = price - atr * float(cfg.atr_stop_mult)
                    tp = price + atr * float(cfg.atr_tp_mult)
                    amount = risk.size(ex, cfg.symbol, price, stop)
                    if amount > 0:
                        executor.enter(cfg.symbol, price, amount, stop, tp)
                    else:
                        log.info("size rounded to zero")

            time.sleep(cfg.poll_seconds)

        except Exception as exc:
            log.exception("loop error: %s", exc)
            notify.send(f"ERROR: {exc}")
            time.sleep(cfg.poll_seconds * 3)

    notify.send("bot stopped")
    state.close()


if __name__ == "__main__":
    run()
'@

New-File "backtest.py" @'
"""Backtest the same strategy on historical candles with fees + slippage."""
import argparse
import sys

from bot.config import Config
from bot.exchange import build
from bot.strategy import build_frame

FEE = 0.001
SLIP = 0.0005


def fetch_all(ex, symbol, timeframe, limit=5000):
    out, since = [], None
    while len(out) < limit:
        batch = ex.fetch_ohlcv(symbol, timeframe, since=since, limit=1000)
        if not batch:
            break
        out += batch
        since = batch[-1][0] + 1
        if len(batch) < 1000:
            break
    return out[:limit]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="BTC/USDT")
    ap.add_argument("--timeframe", default="15m")
    ap.add_argument("--candles", type=int, default=5000)
    args = ap.parse_args()

    cfg = Config.load()
    ex = build(cfg)
    df = build_frame(fetch_all(ex, args.symbol, args.timeframe, args.candles), cfg)
    df = df.dropna().reset_index(drop=True)

    equity, peak, max_dd = 1000.0, 1000.0, 0.0
    pos = None
    trades = []

    for i in range(1, len(df)):
        row, prev = df.iloc[i], df.iloc[i - 1]
        price = float(row.open)

        if pos:
            hit_stop = row.low <= pos["stop"]
            hit_tp = row.high >= pos["tp"]
            if hit_stop or hit_tp:
                exit_px = pos["stop"] * (1 - SLIP) if hit_stop else pos["tp"] * (1 - SLIP)
                pnl = (exit_px - pos["entry"]) * pos["amount"] - exit_px * pos["amount"] * FEE
                equity += pnl
                trades.append(pnl)
                pos = None
            elif prev["exit_signal"]:
                exit_px = price * (1 - SLIP)
                pnl = (exit_px - pos["entry"]) * pos["amount"] - exit_px * pos["amount"] * FEE
                equity += pnl
                trades.append(pnl)
                pos = None
        elif prev["long_signal"]:
            entry = price * (1 + SLIP)
            amount = (equity * 0.1) / entry
            pos = {
                "entry": entry, "amount": amount,
                "stop": entry - prev["atr"] * float(cfg.atr_stop_mult),
                "tp": entry + prev["atr"] * float(cfg.atr_tp_mult),
            }

        peak = max(peak, equity)
        max_dd = max(max_dd, (peak - equity) / peak)

    if not trades:
        print("no trades")
        sys.exit(0)

    wins = [t for t in trades if t > 0]
    print(f"trades      : {len(trades)}")
    print(f"win rate    : {len(wins) / len(trades):.1%}")
    print(f"net pnl     : {equity - 1000:.2f}")
    print(f"max drawdown: {max_dd:.1%}")
    print(f"final equity: {equity:.2f}")


if __name__ == "__main__":
    main()
'@

New-File "README.md" @'
# Binance spot bot

## Setup
1. python -m venv .venv
2. .\.venv\Scripts\Activate.ps1
3. pip install -r requirements.txt
4. Create API key at https://testnet.binance.vision (Spot only, no Withdraw)
5. Copy-Item .env.example .env, then fill the keys

## Run
python -m bot.main

Start with TESTNET=true and DRY_RUN=true.

## Backtest
python backtest.py --symbol BTC/USDT --candles 5000

## Kill switch
New-Item KILL        # stop opening new positions
Remove-Item KILL     # resume

## Going live
- Set TESTNET=false and DRY_RUN=false after 2+ weeks of paper trading
- Keep QUOTE_ALLOC small
- Run on a VPS in Tokyo or Singapore: docker run -d --restart always --env-file .env
'@

Write-Host ""
Write-Host "setup complete. files:" -ForegroundColor Green
Get-ChildItem -Path $root -Recurse -File | Where-Object { $_.FullName -notlike "*\.venv\*" } |
    ForEach-Object { $_.FullName.Replace($root, "") }