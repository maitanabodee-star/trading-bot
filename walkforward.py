"""Check one parameter set across sequential segments and several symbols."""
import argparse

from types import SimpleNamespace

from bot.breakout import breakout_frame
from bot.exchange import build_public
from backtest import fetch_all
from sweep_breakout import arrays, simulate


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--entry", type=int, default=40)
    ap.add_argument("--exit", dest="exit_lb", type=int, default=20)
    ap.add_argument("--trend", type=int, default=200)
    ap.add_argument("--mult", type=float, default=4.0)
    ap.add_argument("--tf", default="4h")
    ap.add_argument("--segments", type=int, default=6)
    ap.add_argument("--candles", type=int, default=30000)
    ap.add_argument("--symbols", default="BTC/USDT,ETH/USDT,SOL/USDT")
    args = ap.parse_args()

    ex = build_public()
    ns = SimpleNamespace(
        atr_period=14, entry_lookback=args.entry,
        exit_lookback=args.exit_lb, trend_ema=args.trend,
    )

    print(f"tf={args.tf} entry={args.entry} exit={args.exit_lb} "
          f"trend={args.trend} stop={args.mult}x\n")

    grand_positive = grand_total = 0

    for symbol in args.symbols.split(","):
        raw = fetch_all(ex, symbol.strip(), args.tf, args.candles)
        df = breakout_frame(raw, ns).dropna().reset_index(drop=True)
        if len(df) < args.segments * 100:
            print(f"{symbol}: not enough data")
            continue

        print(f"\n{symbol}")
        n = len(df)
        bounds = [int(n * i / args.segments) for i in range(args.segments + 1)]
        positive = 0

        for k in range(args.segments):
            seg = df.iloc[bounds[k]:bounds[k + 1]].reset_index(drop=True)
            st = simulate(*arrays(seg), args.mult)
            grand_total += 1
            if st["pnl"] > 0:
                positive += 1
                grand_positive += 1
            print(f"  seg{k+1} {st['trades']:>3}t  win {st['win']*100:>5.1f}%  "
                  f"pnl {st['pnl']:>8.1f}  dd {st['dd']*100:>5.1f}%  pf {st['pf']:>4.2f}")

        print(f"  -> {positive}/{args.segments} segments positive")

    if grand_total:
        print(f"\nTOTAL: {grand_positive}/{grand_total} segments positive")


if __name__ == "__main__":
    main()