"""One-shot testnet smoke test: buy, place stop, cancel stop, sell."""
import sys
import time

from bot.config import Config
from bot.exchange import build, round_amount, round_price


def main():
    cfg = Config.load()
    if not cfg.testnet:
        print("not on testnet, aborting")
        sys.exit(1)

    ex = build(cfg)
    sym = cfg.symbol
    px = float(ex.fetch_ticker(sym)["last"])
    amount = round_amount(ex, sym, 15.0 / px)
    print(f"symbol {sym} price {px} amount {amount}")
    if amount <= 0:
        print("amount rounded to zero")
        sys.exit(1)

    buy = ex.create_order(sym, "market", "buy", amount)
    fill = float(buy.get("average") or px)
    print(f"BUY ok id={buy['id']} fill={fill}")

    stop_px = round_price(ex, sym, fill * 0.90)
    limit_px = round_price(ex, sym, stop_px * 0.999)
    stop = None
    try:
        stop = ex.create_order(
            sym, "stop_loss_limit", "sell", amount,
            price=limit_px, params={"stopPrice": stop_px},
        )
        print(f"STOP ok id={stop['id']} stopPrice={stop_px}")
    except Exception as exc:
        print(f"STOP FAILED {type(exc).__name__}: {exc}")

    time.sleep(2)
    if stop:
        try:
            ex.cancel_order(stop["id"], sym)
            print("STOP cancel ok")
        except Exception as exc:
            print(f"STOP cancel failed: {exc}")

    sell = ex.create_order(sym, "market", "sell", amount)
    print(f"SELL ok id={sell['id']}")

    free = ex.fetch_balance()["free"]
    print(f"final free USDT={free.get('USDT')} BTC={free.get('BTC')}")


if __name__ == "__main__":
    main()
