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
def build_public() -> ccxt.binance:
    ex = ccxt.binance({"enableRateLimit": True, "options": {"defaultType": "spot"}})
    ex.load_markets()
    return ex