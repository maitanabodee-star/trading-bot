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
    entry_lookback: int
    exit_lookback: int
    trend_ema: int
    atr_period: int
    atr_stop_mult: Decimal
    state_db: str
    kill_file: str
    tg_token: str | None
    tg_chat: str | None

    @classmethod
    def load(cls) -> "Config":
        return cls(
            api_key=_get("BINANCE_KEY"),
            api_secret=_get("BINANCE_SECRET"),
            testnet=_bool("TESTNET", True),
            dry_run=_bool("DRY_RUN", True),
            symbol=_get("SYMBOL", "BTC/USDT"),
            timeframe=_get("TIMEFRAME", "4h"),
            quote_alloc=_dec("QUOTE_ALLOC", "50"),
            max_open_positions=int(_get("MAX_OPEN_POSITIONS", "1")),
            max_daily_loss_quote=_dec("MAX_DAILY_LOSS_QUOTE", "25"),
            max_spread_bps=int(_get("MAX_SPREAD_BPS", "25")),
            poll_seconds=int(_get("POLL_SECONDS", "60")),
            entry_lookback=int(_get("ENTRY_LOOKBACK", "40")),
            exit_lookback=int(_get("EXIT_LOOKBACK", "20")),
            trend_ema=int(_get("TREND_EMA", "200")),
            atr_period=int(_get("ATR_PERIOD", "14")),
            atr_stop_mult=_dec("ATR_STOP_MULT", "4.0"),
            state_db=_get("STATE_DB", "state.db"),
            kill_file=_get("KILL_FILE", "KILL"),
            tg_token=os.environ.get("TG_TOKEN") or None,
            tg_chat=os.environ.get("TG_CHAT") or None,
        )