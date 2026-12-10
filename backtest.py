"""Backtest the same strategy on historical candles with fees + slippage."""
import argparse
import sys

from bot.config import Config
from bot.exchange import build_public
from bot.strategy import build_frame

FEE = 0.001
SLIP = 0.0005


def fetch_all(ex, symbol, timeframe, limit=5000):
    tf_ms = ex.parse_timeframe(timeframe) * 1000
    now = ex.milliseconds()
    since = now - tf_ms * (limit + 10)
    out, seen = [], set()

    while len(out) < limit:
        batch = ex.fetch_ohlcv(symbol, timeframe, since=since, limit=1000)
        if not batch:
            break
        for candle in batch:
            if candle[0] not in seen:
                seen.add(candle[0])
                out.append(candle)
        since = batch[-1][0] + tf_ms
        if since > now:
            break

    out = out[-limit:]
    print(f"[history] {symbol} {timeframe}: {len(out)}/{limit} candles", file=sys.stderr)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="BTC/USDT")
    ap.add_argument("--timeframe", default="15m")
    ap.add_argument("--candles", type=int, default=5000)
    args = ap.parse_args()

    cfg = Config.load()
    ex = build_public()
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