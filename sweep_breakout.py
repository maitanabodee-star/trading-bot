"""Donchian breakout with a trailing-only exit. No fixed take profit."""
import argparse
import itertools
from types import SimpleNamespace

from bot.config import Config
from bot.breakout import breakout_frame
from bot.exchange import build_public
from backtest import FEE, SLIP, fetch_all

GRID = {
    "timeframe": ["1h", "4h"],
    "entry_lookback": [20, 40, 55],
    "exit_lookback": [10, 20],
    "atr_stop_mult": [2.0, 3.0, 4.0],
    "trend_ema": [0, 200],
}


def simulate(o, h, l, c, sig, exsig, atr, mult):
    equity, peak, max_dd = 1000.0, 1000.0, 0.0
    pos = None
    pnls = []

    for i in range(1, len(o)):
        if pos:
            stop, entry, amount = pos
            stop = max(stop, c[i - 1] - atr[i - 1] * mult)
            pos = (stop, entry, amount)

            if l[i] <= stop:
                exit_px = stop * (1 - SLIP)
            elif exsig[i - 1]:
                exit_px = o[i] * (1 - SLIP)
            else:
                exit_px = None

            if exit_px is not None:
                pnl = (exit_px - entry) * amount - exit_px * amount * FEE
                equity += pnl
                pnls.append(pnl)
                pos = None
        elif sig[i - 1] and atr[i - 1] > 0:
            entry = o[i] * (1 + SLIP)
            pos = (entry - atr[i - 1] * mult, entry, (equity * 0.1) / entry)

        peak = max(peak, equity)
        max_dd = max(max_dd, (peak - equity) / peak)

    if not pnls:
        return {"trades": 0, "win": 0.0, "pnl": 0.0, "dd": 0.0, "pf": 0.0}

    wins = [p for p in pnls if p > 0]
    gross_loss = abs(sum(p for p in pnls if p <= 0)) or 1e-9
    return {
        "trades": len(pnls),
        "win": len(wins) / len(pnls),
        "pnl": equity - 1000.0,
        "dd": max_dd,
        "pf": sum(wins) / gross_loss,
    }


def arrays(df):
    return (
        df.open.to_numpy(), df.high.to_numpy(), df.low.to_numpy(),
        df.close.to_numpy(), df.long_signal.to_numpy(),
        df.exit_signal.to_numpy(), df.atr.to_numpy(),
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="BTC/USDT")
    ap.add_argument("--candles", type=int, default=12000)
    ap.add_argument("--min-trades", type=int, default=8)
    args = ap.parse_args()

    Config.load()
    ex = build_public()

    keys = list(GRID)
    combos = list(itertools.product(*(GRID[k] for k in keys)))
    print(f"{len(combos)} combos on {args.symbol}, min {args.min_trades} trades\n")

    raw_cache, rows = {}, []

    for values in combos:
        p = dict(zip(keys, values))
        tf = p["timeframe"]
        if tf not in raw_cache:
            raw_cache[tf] = fetch_all(ex, args.symbol, tf, args.candles)
        if len(raw_cache[tf]) < 500:
            continue

        ns = SimpleNamespace(atr_period=14, **p)
        df = breakout_frame(raw_cache[tf], ns).dropna().reset_index(drop=True)
        if len(df) < 400:
            continue

        mult = p["atr_stop_mult"]
        cut = int(len(df) * 0.7)
        tr = simulate(*arrays(df.iloc[:cut]), mult)
        if tr["trades"] < args.min_trades:
            continue
        te = simulate(*arrays(df.iloc[cut:]), mult)

        rows.append({**p, **{f"tr_{k}": v for k, v in tr.items()},
                     **{f"te_{k}": v for k, v in te.items()}})
        print(f"  kept {len(rows)} | {p} train={tr['trades']}t {tr['pnl']:.1f}", end="\r")

    print()
    if not rows:
        print(f"nothing reached {args.min_trades} trades")
        return

    rows.sort(key=lambda r: r["tr_pnl"], reverse=True)

    print(f"\n{'tf':>3} {'entry':>5} {'exit':>4} {'trd':>4} {'stp':>4} | "
          f"{'n':>4} {'win%':>5} {'pnl':>7} {'dd%':>5} {'pf':>4} | "
          f"{'OOSn':>4} {'OOSpnl':>7} {'OOSpf':>6}")
    for r in rows[:15]:
        print(f"{r['timeframe']:>3} {r['entry_lookback']:>5} {r['exit_lookback']:>4} "
              f"{r['trend_ema']:>4} {r['atr_stop_mult']:>4} | "
              f"{r['tr_trades']:>4} {r['tr_win']*100:>5.1f} {r['tr_pnl']:>7.1f} "
              f"{r['tr_dd']*100:>5.1f} {r['tr_pf']:>4.2f} | "
              f"{r['te_trades']:>4} {r['te_pnl']:>7.1f} {r['te_pf']:>6.2f}")


if __name__ == "__main__":
    main()