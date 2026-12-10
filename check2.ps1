$root = "D:\trading-bot"
Set-Location $root
$script:fail = 0

$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    Write-Host "venv python not found at $py" -ForegroundColor Red
    exit 1
}

function Check($name, $ok, $detail) {
    if ($ok) {
        Write-Host "[PASS] $name" -ForegroundColor Green
    } else {
        Write-Host "[FAIL] $name  $detail" -ForegroundColor Red
        $script:fail++
    }
}

Write-Host "`n=== project files ===" -ForegroundColor Cyan
$files = @(
    "bot\main.py", "bot\config.py", "bot\breakout.py", "bot\executor.py",
    "bot\risk.py", "bot\state.py", "bot\exchange.py", "bot\notify.py",
    ".env", "backtest.py", "dashboard.py"
)
$missing = $files | Where-Object { -not (Test-Path $_) }
Check "all files present" ($missing.Count -eq 0) ($missing -join ", ")

$empty = Get-ChildItem -Recurse -File -Filter *.py |
    Where-Object { $_.Length -eq 0 -and $_.Name -ne "__init__.py" -and $_.FullName -notlike "*\.venv\*" }
Check "no empty source files" ($empty.Count -eq 0) ($empty.FullName -join ", ")

Write-Host "`n=== syntax ===" -ForegroundColor Cyan
& $py -m compileall -q bot backtest.py dashboard.py | Out-Null
Check "python compiles" ($LASTEXITCODE -eq 0)

Write-Host "`n=== config ===" -ForegroundColor Cyan
$cfg = & $py -c "from bot.config import Config; c=Config.load(); print(c.symbol, c.timeframe, c.entry_lookback, c.exit_lookback, c.trend_ema, c.atr_stop_mult, c.dry_run)" 2>&1
Write-Host "  $cfg"
Check "config loads" ($LASTEXITCODE -eq 0)
Check "params match validated set" ($cfg -match "BTC/USDT 4h 40 20 200 4.0 (true|false)")

$envText = Get-Content .env -Raw
Check "api key present" ($envText -match "(?m)^\s*BINANCE_KEY\s*=\s*\S{10,}")
Check "secret present" ($envText -match "(?m)^\s*BINANCE_SECRET\s*=\s*\S{10,}")
Check "TESTNET=true" ($envText -match "(?m)^\s*TESTNET\s*=\s*true")
if ($envText -match "(?m)^\s*DRY_RUN\s*=\s*(\w+)") { Write-Host "  DRY_RUN=$($Matches[1])" }
Check "DRY_RUN is set" ($envText -match "(?m)^\s*DRY_RUN\s*=\s*(true|false)")

Write-Host "`n=== kill switch ===" -ForegroundColor Cyan
Check "no KILL file" (-not (Test-Path "KILL"))

Write-Host "`n=== connectivity ===" -ForegroundColor Cyan
$bal = & $py -c "from bot.config import Config; from bot.exchange import build; c=Config.load(); ex=build(c); b=ex.fetch_balance(); print(b['free'].get('USDT'), b['free'].get('BTC'))" 2>&1
Write-Host "  balance: $bal"
Check "testnet auth works" ($LASTEXITCODE -eq 0)
$usdt = 0
if ($bal -match "^\s*([\d.]+)") { $usdt = [double]$Matches[1] }
Check "USDT balance >= 10" ($usdt -ge 10) "got $usdt"

$bars = & $py -c "from bot.exchange import build_public; print(len(build_public().fetch_ohlcv('BTC/USDT','4h',limit=260)))" 2>&1
Check "mainnet feed returns 260 bars" ($bars -match "260") "got $bars"

Write-Host "`n=== runtime ===" -ForegroundColor Cyan
$pyProc = @(Get-Process python -ErrorAction SilentlyContinue)
Check "python processes running (expect 2: bot + dashboard)" ($pyProc.Count -ge 2) "found $($pyProc.Count)"

if (Test-Path "bot.log") {
    $age = ((Get-Date) - (Get-Item "bot.log").LastWriteTime).TotalMinutes
    Check "log fresh (< 6 min)" ($age -lt 6) ("stale {0:N1} min" -f $age)
    $errs = Select-String -Path "bot.log" -Pattern "ERROR|Traceback" -Quiet
    Check "log has no errors" (-not $errs)
} else {
    Check "bot.log exists" $false "missing"
}

Write-Host ""
if ($script:fail -eq 0) {
    Write-Host "READY for testnet order test" -ForegroundColor Green
} else {
    Write-Host "$($script:fail) checks failed" -ForegroundColor Red
}
