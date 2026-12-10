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