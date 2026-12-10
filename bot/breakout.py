import pandas as pd

COLUMNS = ["ts", "open", "high", "low", "close", "volume"]


def breakout_frame(ohlcv, p) -> pd.DataFrame:
    df = pd.DataFrame(ohlcv, columns=COLUMNS)

    prev_close = df.close.shift()
    tr = pd.concat(
        [
            df.high - df.low,
            (df.high - prev_close).abs(),
            (df.low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    df["atr"] = tr.ewm(alpha=1 / p.atr_period, adjust=False).mean()

    df["hh"] = df.high.rolling(p.entry_lookback).max().shift()
    df["ll"] = df.low.rolling(p.exit_lookback).min().shift()

    signal = df.close > df.hh
    if p.trend_ema:
        df["ema_trend"] = df.close.ewm(span=p.trend_ema, adjust=False).mean()
        signal &= df.close > df.ema_trend

    df["long_signal"] = signal
    df["exit_signal"] = df.close < df.ll
    return df


def last_closed(df):
    return df.iloc[-2]