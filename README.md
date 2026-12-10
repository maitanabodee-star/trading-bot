# Binance spot bot

## Setup
1. python -m venv .venv
2. .\.venv\Scripts\Activate.ps1
3. pip install -r requirements.txt
4. Create API key at https://testnet.binance.vision (Spot only, no Withdraw)
5. Copy-Item .env.example .env, then fill the keys

## Run
python -m bot.main

Start with TESTNET=true and DRY_RUN=true.

## Backtest
python backtest.py --symbol BTC/USDT --candles 5000

## Kill switch
New-Item KILL        # stop opening new positions
Remove-Item KILL     # resume

## Going live
- Set TESTNET=false and DRY_RUN=false after 2+ weeks of paper trading
- Keep QUOTE_ALLOC small
- Run on a VPS in Tokyo or Singapore: docker run -d --restart always --env-file .env