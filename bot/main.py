import logging
import os
import signal
import time

from .breakout import breakout_frame, last_closed
from .config import Config
from .exchange import build, build_public, check_tradable, round_price
from .executor import Executor
from .notify import Notifier
from .risk import RiskManager
from .state import State

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("bot.log", encoding="utf-8"),
    ],
)
log = logging.getLogger("main")
_running = True


def _stop(signum, frame):
    global _running
    _running = False
    log.info("shutdown requested")


def manage_open(cfg, ex, state, executor, pos, price, atr, row):
    stop, amount = pos["stop"], pos["amount"]

    if price <= stop:
        executor.exit(pos["id"], cfg.symbol, amount, price, "trailing stop")
        return
    if bool(row["exit_signal"]):
        executor.exit(pos["id"], cfg.symbol, amount, price, "channel exit")
        return

    candidate = float(row["close"]) - atr * float(cfg.atr_stop_mult)
    if candidate > stop * 1.0005:
        executor.move_stop(
            pos["id"], cfg.symbol, amount, round_price(ex, cfg.symbol, candidate)
        )
        log.info("stop trailed to %.2f", candidate)


def run():
    cfg = Config.load()
    state = State(cfg.state_db)
    ex = build(cfg)
    data = build_public()
    check_tradable(ex, cfg.symbol, cfg.quote_alloc)
    notify = Notifier(cfg.tg_token, cfg.tg_chat)
    risk = RiskManager(cfg, state)
    executor = Executor(cfg, ex, state, notify)

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    max_runtime = int(os.environ.get("MAX_RUNTIME_SECONDS", "0"))
    deadline = time.time() + max_runtime if max_runtime else None

    notify.send(
        f"bot started | {cfg.symbol} {cfg.timeframe} | "
        f"testnet={cfg.testnet} dry_run={cfg.dry_run} "
        f"max_runtime={max_runtime or 'none'}"
    )

    need = cfg.trend_ema + 60
    last_beat = 0.0

    while _running and (deadline is None or time.time() < deadline):
        try:
            if os.path.exists(cfg.kill_file):
                log.info("kill file present, sleeping")
                time.sleep(cfg.poll_seconds)
                continue

            ohlcv = data.fetch_ohlcv(cfg.symbol, cfg.timeframe, limit=need)
            if len(ohlcv) < need:
                log.warning("only %s/%s candles, retrying", len(ohlcv), need)
                time.sleep(cfg.poll_seconds)
                continue

            df = breakout_frame(ohlcv, cfg)
            row = last_closed(df)
            price = float(data.fetch_ticker(cfg.symbol)["last"])
            atr = float(row["atr"])

            pos = state.open_position(cfg.symbol)

            if time.time() - last_beat > 300:
                log.info(
                    "alive | price=%.2f atr=%.4f atr%%=%.2f open=%s",
                    price, atr, atr / price * 100, bool(pos),
                )
                last_beat = time.time()

            if pos:
                manage_open(cfg, ex, state, executor, pos, price, atr, row)
            elif bool(row["long_signal"]) and atr > 0:
                decision = risk.check_entry(ex, cfg.symbol, price)
                if not decision.ok:
                    log.info("entry blocked: %s", decision.reason)
                else:
                    stop = price - atr * float(cfg.atr_stop_mult)
                    amount = risk.size(ex, cfg.symbol, price, stop)
                    if amount > 0:
                        executor.enter(cfg.symbol, price, amount, stop, 0.0)
                    else:
                        log.info("size rounded to zero")

            time.sleep(cfg.poll_seconds)

        except Exception as exc:
            log.exception("loop error: %s", exc)
            notify.send(f"ERROR: {exc}")
            time.sleep(cfg.poll_seconds * 3)

    log.info("runtime limit reached or stopped")
    notify.send("bot stopped")
    state.close()


if __name__ == "__main__":
    run()