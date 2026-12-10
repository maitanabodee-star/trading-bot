"""Grid-sweep the strategy, tune on the first 70% of data, verify on the last 30%."""
import argparse
import itertools
import sys
from dataclasses import replace

from bot.config import Config
from bot.exchange import build_public
from bot.strategy import build_frame
from backtest import FEE, SLIP, fetch_all

GRID = {
    "timeframe": ["15m", "1h"],
    "fast_ema": [5, 9, 21],
    "slow_ema": [21, 34, 55],
    "trend_ema": [100, 200],
    "atr_stop_mult": ["1.0", "1.5", "2.5"],
    "atr_tp_mult": ["2.0", "3.0", "5.0"],
}


def simulate(o, h, l, sig, exsig, atr, cfg):
    stop_mult = float(cfg.atr_stop_mult)
    tp_mult = float(cfg.atr_tp_mult)
    equity, peak, max_dd = 1000.0, 1000.0, 0.0
    pos = None
    pnls = []

    for i in range(1, len(o)):
        price = o[i]

        if pos:
            if l[i] <= pos[0]:
                exit_px = pos[0] * (1 - SLIP)
            elif h[i] >= pos[1]:
                exit_px = pos[1] * (1 - SLIP)
            elif exsig[i - 1]:
                exit_px = price * (1 - SLIP)
            else:
                exit_px = None

            if exit_px is not None:
                pnl = (exit_px - pos[2]) * pos[3] - exit_px * pos[3] * FEE
                equity += pnl
                pnls.append(pnl)
                pos = None
        elif sig[i - 1] and atr[i - 1] > 0:
            entry = price * (1 + SLIP)
            a = atr[i - 1]
            pos = (entry - a * stop_mult, entry + a * tp_mult, entry, (equity * 0.1) / entry)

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
        df.long_signal.to_numpy(), df.exit_signal.to_numpy(), df.atr.to_numpy(),
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="BTC/USDT")
    ap.add_argument("--candles", type=int, default=12000)
    ap.add_argument("--min-trades", type=int, default=8)
    args = ap.parse_args()

    base = Config.load()
    ex = build_public()

    keys = list(GRID)
    combos = list(itertools.product(*(GRID[k] for k in keys)))
    print(f"{len(combos)} combos on {args.symbol}, min {args.min_trades} trades\n")

    raw_cache, rows = {}, []

    for n, values in enumerate(combos, 1):
        params = dict(zip(keys, values))
        cfg = replace(base, **params)
        if cfg.fast_ema >= cfg.slow_ema or cfg.slow_ema >= cfg.trend_ema:
            continue

        tf = params["timeframe"]
        if tf not in raw_cache:
            raw_cache[tf] = fetch_all(ex, args.symbol, tf, args.candles)
        if len(raw_cache[tf]) < 500:
            continue

        df = build_frame(raw_cache[tf], cfg).dropna().reset_index(drop=True)
        if len(df) < 400:
            continue

        cut = int(len(df) * 0.7)
        tr = simulate(*arrays(df.iloc[:cut]), cfg)
        if tr["trades"] < args.min_trades:
            continue
        te = simulate(*arrays(df.iloc[cut:]), cfg)

        rows.append({**params, **{f"tr_{k}": v for k, v in tr.items()},
                     **{f"te_{k}": v for k, v in te.items()}})
        print(f"  kept {len(rows)} | {params} train={tr['trades']}t {tr['pnl']:.1f}", end="\r")

    print()
    if not rows:
        print(f"still nothing at {args.min_trades} trades. lower --min-trades")
        return

    rows.sort(key=lambda r: r["tr_pnl"], reverse=True)

    print(f"\n{'tf':>3} {'fast':>4} {'slow':>4} {'trd':>4} {'stp':>4} {'tp':>4} | "
          f"{'n':>4} {'win%':>5} {'pnl':>7} {'dd%':>5} {'pf':>4} | "
          f"{'OOSn':>4} {'OOSpnl':>7} {'OOSpf':>6}")
    for r in rows[:15]:
        print(f"{r['timeframe']:>3} {r['fast_ema']:>4} {r['slow_ema']:>4} "
              f"{r['trend_ema']:>4} {r['atr_stop_mult']:>4} {r['atr_tp_mult']:>4} | "
              f"{r['tr_trades']:>4} {r['tr_win']*100:>5.1f} {r['tr_pnl']:>7.1f} "
              f"{r['tr_dd']*100:>5.1f} {r['tr_pf']:>4.2f} | "
              f"{r['te_trades']:>4} {r['te_pnl']:>7.1f} {r['te_pf']:>6.2f}")


if __name__ == "__main__":
    main()