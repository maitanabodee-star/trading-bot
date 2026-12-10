"""Local dashboard. Read-only except the kill switch. Binds to 127.0.0.1."""
import os
import sqlite3
import time
from datetime import datetime, timezone

import pandas as pd
from flask import Flask, jsonify, render_template_string

from bot.config import Config
from bot.exchange import build_public
from bot.state import State

cfg = Config.load()
State(cfg.state_db).close()
app = Flask(__name__)

CACHE = {"ts": 0.0, "data": None}


def market():
    now = time.time()
    if CACHE["data"] and now - CACHE["ts"] < 30:
        return CACHE["data"]

    try:
        ex = build_public()
        need = max(cfg.entry_lookback, cfg.trend_ema) + 30
        ohlcv = ex.fetch_ohlcv(cfg.symbol, cfg.timeframe, limit=need)
        df = pd.DataFrame(ohlcv, columns=["ts", "o", "h", "l", "c", "v"])
        prev = df.c.shift()
        tr = pd.concat(
            [df.h - df.l, (df.h - prev).abs(), (df.l - prev).abs()], axis=1
        ).max(axis=1)
        atr = float(tr.ewm(alpha=1 / cfg.atr_period, adjust=False).mean().iloc[-2])
        hh = float(df.h.rolling(cfg.entry_lookback).max().shift().iloc[-2])
        ll = float(df.l.rolling(cfg.entry_lookback).min().shift().iloc[-2])
        ema = float(df.c.ewm(span=cfg.trend_ema, adjust=False).mean().iloc[-2])
        price = float(ex.fetch_ticker(cfg.symbol)["last"])
        book = ex.fetch_order_book(cfg.symbol, limit=5)
        bid, ask = book["bids"][0][0], book["asks"][0][0]
        spread = (ask - bid) / ((ask + bid) / 2) * 10_000

        data = {
            "price": price, "atr": atr, "atr_pct": atr / price * 100,
            "trigger": hh, "floor": ll, "ema": ema, "spread": spread,
            "above_trend": price > ema,
        }
    except Exception as exc:
        data = {"error": str(exc)}

    CACHE.update(ts=now, data=data)
    return data


def db():
    conn = sqlite3.connect(cfg.state_db, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def path_svg(rows):
    if not rows:
        return ""
    eq, acc = 0.0, []
    for r in rows:
        eq += r["pnl"] or 0
        acc.append(eq)
    lo, hi = min(acc + [0.0]), max(acc + [0.0])
    span = (hi - lo) or 1.0
    pts = []
    for i, v in enumerate(acc):
        x = i / max(len(acc) - 1, 1) * 600
        y = 96 - (v - lo) / span * 82
        pts.append(f"{x:.1f},{y:.1f}")
    colour = "#3fb950" if acc[-1] >= 0 else "#f85149"
    return (
        f'<polyline points="{" ".join(pts)}" fill="none" stroke="{colour}" '
        'stroke-width="1.6" stroke-linejoin="round"/>'
    )


PAGE = """
<!doctype html>
<html lang="th">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>bot · {{ symbol }}</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body { margin:0; background:#0b0e13; color:#d5dae2;
         font:13px/1.55 ui-monospace,"Cascadia Mono",Consolas,monospace; padding:20px; }
  .wrap { max-width:1080px; margin:0 auto; }
  header { display:flex; flex-wrap:wrap; gap:10px; align-items:center;
           justify-content:space-between; margin-bottom:18px;
           padding-bottom:14px; border-bottom:1px solid #21262d; }
  .title { font-size:15px; font-weight:600; letter-spacing:.3px; }
  .sub { color:#6b7280; font-size:11px; margin-top:3px; }
  .chips { display:flex; gap:6px; flex-wrap:wrap; }
  .chip { font-size:10px; padding:3px 9px; border-radius:20px;
          border:1px solid #2d333b; color:#8b949e; text-transform:uppercase;
          letter-spacing:.6px; }
  .chip.ok { color:#3fb950; border-color:#1f4d2b; background:#0d1f13; }
  .chip.bad { color:#f85149; border-color:#5c1f1f; background:#1f0d0d; }
  .chip.warn { color:#d29922; border-color:#5c4516; background:#1f1a0d; }
  section { margin-bottom:18px; }
  h2 { font-size:10px; text-transform:uppercase; letter-spacing:1px;
       color:#6b7280; margin:0 0 9px; font-weight:600; }
  .row { display:grid; gap:10px; }
  .k4 { grid-template-columns:repeat(4,1fr); }
  .k6 { grid-template-columns:repeat(6,1fr); }
  .k2 { grid-template-columns:2fr 1fr; }
  .card { background:#11151c; border:1px solid #21262d; border-radius:9px; padding:13px; }
  .card.hi { border-color:#30363d; background:#151a22; }
  .lbl { font-size:10px; color:#6b7280; text-transform:uppercase; letter-spacing:.6px; }
  .val { font-size:20px; margin-top:5px; font-variant-numeric:tabular-nums; }
  .val.sm { font-size:15px; }
  .pos { color:#3fb950; } .neg { color:#f85149; } .amber { color:#d29922; }
  .muted { color:#6b7280; }
  .bar { height:7px; background:#1c222b; border-radius:4px; overflow:hidden; margin:9px 0 6px; }
  .bar > i { display:block; height:100%; background:#d29922; transition:width .4s; }
  .bar.hit > i { background:#3fb950; }
  button { background:#1c222b; color:#d5dae2; border:1px solid #30363d;
           border-radius:7px; padding:9px 16px; font:inherit; cursor:pointer; }
  button:hover { background:#252c37; }
  button.danger { border-color:#5c1f1f; color:#f85149; }
  button.danger:hover { background:#1f0d0d; }
  table { width:100%; border-collapse:collapse; font-size:11.5px; }
  th { text-align:left; color:#6b7280; font-weight:500; padding:6px 8px;
       border-bottom:1px solid #21262d; text-transform:uppercase; font-size:10px; letter-spacing:.5px; }
  td { padding:6px 8px; border-bottom:1px solid #171c24; font-variant-numeric:tabular-nums; }
  tr:last-child td { border-bottom:none; }
  svg { display:block; width:100%; height:104px; }
  .kv { display:flex; justify-content:space-between; gap:12px; padding:4px 0;
        border-bottom:1px solid #171c24; font-size:12px; }
  .kv:last-child { border-bottom:none; }
  footer { margin-top:22px; padding-top:12px; border-top:1px solid #21262d;
           color:#6b7280; font-size:11px; display:flex; flex-wrap:wrap; gap:16px; }
  .empty { color:#4b5563; padding:14px; text-align:center; font-size:11.5px; }
  @media (max-width:760px) {
    .k4,.k6 { grid-template-columns:repeat(2,1fr); }
    .k2 { grid-template-columns:1fr; }
  }
</style>
</head>
<body>
<div class="wrap">

<header>
  <div>
    <div class="title">{{ symbol }} · {{ timeframe }}</div>
    <div class="sub">entry {{ entry }} · exit {{ exit_lb }} · trend {{ trend }} · stop {{ mult }}x ATR</div>
  </div>
  <div class="chips">
    <span class="chip" id="c-mode">-</span>
    <span class="chip" id="c-state">-</span>
    <span class="chip" id="c-health">-</span>
  </div>
</header>

<section>
  <h2>ตลาด</h2>
  <div class="row k4">
    <div class="card"><div class="lbl">ราคา</div><div class="val" id="price">-</div></div>
    <div class="card"><div class="lbl">ATR %</div><div class="val" id="atr">-</div></div>
    <div class="card"><div class="lbl">spread bps</div><div class="val" id="spread">-</div></div>
    <div class="card"><div class="lbl">เหนือ EMA {{ trend }}</div><div class="val" id="trend">-</div></div>
  </div>
</section>

<section>
  <h2>ความพร้อมเข้าไม้</h2>
  <div class="card hi">
    <div class="kv"><span class="muted">ต้องทะลุ</span><span id="trigger">-</span></div>
    <div class="bar" id="barwrap"><i id="bar" style="width:0%"></i></div>
    <div class="kv"><span class="muted">ระยะถึงจุดเข้า</span><span id="dist">-</span></div>
    <div class="kv"><span class="muted">พื้น 40 แท่ง</span><span id="floor">-</span></div>
    <div class="kv"><span class="muted">สถานะ</span><span id="ready">-</span></div>
  </div>
</section>

<section>
  <h2>โพซิชัน</h2>
  <div id="position"></div>
</section>

<section>
  <h2>ผลการเทรด</h2>
  <div class="row k6">
    <div class="card"><div class="lbl">PnL วันนี้</div><div class="val sm" id="today">-</div></div>
    <div class="card"><div class="lbl">PnL รวม</div><div class="val sm" id="total">-</div></div>
    <div class="card"><div class="lbl">เทรด</div><div class="val sm" id="closed">-</div></div>
    <div class="card"><div class="lbl">win rate</div><div class="val sm" id="winrate">-</div></div>
    <div class="card"><div class="lbl">profit factor</div><div class="val sm" id="pf">-</div></div>
    <div class="card"><div class="lbl">max DD</div><div class="val sm" id="dd">-</div></div>
  </div>
</section>

<section>
  <h2>equity</h2>
  <div class="card"><svg id="chart" viewBox="0 0 600 104" preserveAspectRatio="none"></svg></div>
</section>

<section>
  <h2>เทรดล่าสุด</h2>
  <div class="card" style="padding:6px">
    <table>
      <thead><tr><th>ปิดเมื่อ</th><th>เข้า</th><th>ออก</th><th>จำนวน</th><th>PnL</th></tr></thead>
      <tbody id="rows"><tr><td colspan="5" class="empty">ยังไม่มีเทรด</td></tr></tbody>
    </table>
  </div>
</section>

<section>
  <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">
    <button id="kill" class="danger">kill switch</button>
    <span id="msg" class="muted" style="font-size:11.5px"></span>
  </div>
</section>

<footer>
  <span>heartbeat <span id="hb">-</span></span>
  <span>DB {{ db }}</span>
  <span>รีเฟรช <span id="ts">-</span></span>
</footer>

</div>

<script>
const n = (v, d = 2) => v == null ? "-" : Number(v).toFixed(d);
const sgn = v => v == null ? "-" : (v >= 0 ? "+" : "") + Number(v).toFixed(2);
const set = (id, txt, cls) => {
  const el = document.getElementById(id);
  el.textContent = txt;
  if (cls !== undefined) el.className = el.className.replace(/\\b(pos|neg|amber)\\b/g, "").trim() + " " + cls;
};

async function load() {
  let d;
  try {
    d = await (await fetch("/api/status")).json();
  } catch (e) { return; }

  document.getElementById("c-mode").textContent = d.mode;
  document.getElementById("c-mode").className = "chip " + (d.dry_run ? "warn" : "bad");

  const st = document.getElementById("c-state");
  st.textContent = d.killed ? "KILLED" : "RUNNING";
  st.className = "chip " + (d.killed ? "bad" : "ok");

  const hb = document.getElementById("c-health");
  hb.textContent = d.health;
  hb.className = "chip " + (d.health === "OK" ? "ok" : "bad");

  const m = d.market || {};
  set("price", n(m.price), "");
  set("atr", m.atr_pct == null ? "-" : n(m.atr_pct) + "%", m.atr_pct > 5 ? "amber" : "");
  set("spread", n(m.spread, 1), m.spread > 25 ? "amber" : "");
  set("trend", m.above_trend ? "ใช่" : "ไม่", m.above_trend ? "pos" : "neg");

  if (m.trigger) {
    set("trigger", n(m.trigger), "");
    set("floor", n(m.floor), "");
    const pct = Math.max(0, Math.min(100, (m.price - m.floor) / ((m.trigger - m.floor) || 1) * 100));
    document.getElementById("bar").style.width = pct.toFixed(1) + "%";
    document.getElementById("barwrap").className = "bar" + (m.price >= m.trigger ? " hit" : "");
    const gap = (m.trigger - m.price) / m.price * 100;
    set("dist", gap <= 0 ? "ทะลุแล้ว" : n(gap) + "% ใต้จุดเข้า", gap <= 0 ? "pos" : "");
    set("ready", d.can_enter ? "พร้อม" : d.blocked || "-", d.can_enter ? "pos" : "amber");
  }

  const p = d.position;
  document.getElementById("position").innerHTML = p ? `
    <div class="card hi">
      <div class="kv"><span class="muted">เข้า / จำนวน</span><span>${n(p.entry)} · ${n(p.amount, 6)}</span></div>
      <div class="kv"><span class="muted">stop</span><span>${n(p.stop)} (${n(p.stop_dist)}%)</span></div>
      <div class="kv"><span class="muted">unrealized</span><span class="${p.upnl >= 0 ? "pos" : "neg"}">${sgn(p.upnl)}</span></div>
      <div class="kv"><span class="muted">เปิดเมื่อ</span><span class="muted">${p.opened}</span></div>
    </div>` : '<div class="card"><div class="empty">ไม่มีโพซิชัน</div></div>';

  set("today", sgn(d.today_pnl), d.today_pnl >= 0 ? "pos" : "neg");
  set("total", sgn(d.total_pnl), d.total_pnl >= 0 ? "pos" : "neg");
  set("closed", d.closed, "");
  set("winrate", d.closed ? n(d.winrate, 1) + "%" : "-", d.winrate >= 33 ? "pos" : "neg");
  set("pf", d.closed ? n(d.pf) : "-", d.pf >= 1.2 ? "pos" : "neg");
  set("dd", d.closed ? n(d.dd, 1) + "%" : "-", "");

  document.getElementById("chart").innerHTML = d.path ||
    '<text x="300" y="55" fill="#4b5563" font-size="11" text-anchor="middle">no closed trades</text>';

  document.getElementById("rows").innerHTML = d.trades.length ? d.trades.map(t => `
    <tr><td>${t.closed_at}</td><td>${n(t.entry)}</td><td>${n(t.exit_price)}</td>
    <td>${n(t.amount, 6)}</td><td class="${t.pnl >= 0 ? "pos" : "neg"}">${sgn(t.pnl)}</td></tr>`
  ).join("") : '<tr><td colspan="5" class="empty">ยังไม่มีเทรด</td></tr>';

  document.getElementById("hb").textContent = d.hb_age == null ? "-" : d.hb_age + " วินาทีที่แล้ว";
  document.getElementById("ts").textContent = new Date().toLocaleTimeString();
}

document.getElementById("kill").onclick = async () => {
  const d = await (await fetch("/api/kill", { method: "POST" })).json();
  document.getElementById("msg").textContent = d.message;
  load();
};

load();
setInterval(load, 5000);
</script>
</body>
</html>
"""


@app.route("/")
def index():
    return render_template_string(
        PAGE, symbol=cfg.symbol, timeframe=cfg.timeframe,
        entry=cfg.entry_lookback, exit_lb=cfg.exit_lookback,
        trend=cfg.trend_ema, mult=float(cfg.atr_stop_mult), db=cfg.state_db,
    )


@app.route("/api/status")
def status():
    conn = db()
    try:
        closed_rows = conn.execute(
            "SELECT * FROM positions WHERE status='closed' ORDER BY closed_at"
        ).fetchall()
        open_row = conn.execute(
            "SELECT * FROM positions WHERE status='open' LIMIT 1"
        ).fetchone()
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        today_row = conn.execute(
            "SELECT realized FROM daily WHERE day=?", (day,)
        ).fetchone()
        recent = list(reversed(closed_rows))[:20]
    finally:
        conn.close()

    m = market() or {}
    price = m.get("price") or 0

    total = sum(r["pnl"] or 0 for r in closed_rows)
    wins = [r["pnl"] for r in closed_rows if (r["pnl"] or 0) > 0]
    losses = [r["pnl"] for r in closed_rows if (r["pnl"] or 0) <= 0]
    gross_loss = abs(sum(losses)) or 0.0

    eq, peak, dd = 0.0, 0.0, 0.0
    for r in closed_rows:
        eq += r["pnl"] or 0
        peak = max(peak, eq)
        dd = max(dd, peak - eq)

    hb_age = None
    if os.path.exists("bot.log"):
        hb_age = int(time.time() - os.path.getmtime("bot.log"))
    health = "OK" if hb_age is not None and hb_age < 360 else "STALE"

    position = None
    if open_row:
        entry = open_row["entry"]
        position = {
            "entry": entry, "amount": open_row["amount"], "stop": open_row["stop"],
            "stop_dist": (entry - open_row["stop"]) / entry * 100,
            "upnl": (price - entry) * open_row["amount"] if price else 0.0,
            "opened": (open_row["opened_at"] or "")[5:16].replace("T", " "),
        }

    blocked = ""
    if m.get("spread", 0) > cfg.max_spread_bps:
        blocked = "spread กว้าง"
    elif not m.get("above_trend"):
        blocked = "ใต้ EMA trend"

    return jsonify({
        "mode": "TESTNET" if cfg.testnet else "MAINNET",
        "dry_run": cfg.dry_run,
        "killed": os.path.exists(cfg.kill_file),
        "health": health,
        "hb_age": hb_age,
        "market": m,
        "can_enter": bool(m.get("above_trend")) and not position and not blocked,
        "blocked": blocked,
        "position": position,
        "today_pnl": today_row["realized"] if today_row else 0.0,
        "total_pnl": total,
        "closed": len(closed_rows),
        "winrate": len(wins) / len(closed_rows) * 100 if closed_rows else 0.0,
        "pf": sum(wins) / gross_loss if gross_loss else 0.0,
        "dd": dd,
        "path": path_svg(closed_rows),
        "trades": [
            {
                "entry": r["entry"], "exit_price": r["exit_price"],
                "amount": r["amount"], "pnl": r["pnl"] or 0,
                "closed_at": (r["closed_at"] or "")[5:16].replace("T", " "),
            }
            for r in recent
        ],
    })


@app.route("/api/kill", methods=["POST"])
def kill():
    if os.path.exists(cfg.kill_file):
        os.remove(cfg.kill_file)
        return jsonify({"message": "ปลดล็อกแล้ว บอทจะเริ่มเปิดไม้ใหม่"})
    open(cfg.kill_file, "w").close()
    return jsonify({"message": "หยุดเปิดไม้ใหม่ (โพซิชันเดิมยังถูกจัดการ)"})


if __name__ == "__main__":
    print(f"http://127.0.0.1:5000")
    app.run(host="127.0.0.1", port=5000, debug=False)