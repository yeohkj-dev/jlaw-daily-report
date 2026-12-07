"""模拟交易（Paper trading）：$2,000 模拟账户，照网站的规则买卖，看选股和策略在真实行情里是否有效。

用户 2026-12-07 要求：从 2026-12-07 开始（原本到 12-31，之后要求可以延长，期间在 模拟交易/config.json），用 J Law 选股（每日选股 A0 / A3 / A4 的「盘中买点提醒」）。
规则（全部照网站已有的规则，不额外挑股）：
  买：盘中买点提醒（tools/intraday_alerts.py）触发时，用提醒价买入（那根 2 小时 / 60 分钟K线的收盘价）。
      最终灯号（量化红绿灯和 J Law 大盘灯取较严的）红灯不买；绿灯每笔最多亏账户 1%、黄灯 0.5%（和网站一样），
      仓位 = 账户净值 × 风险 ÷ 止损幅度（A0 8% → 绿灯约 12.5%；A3 / A4 15% → 约 6.7%），单只最多 25%，不超过现金。
      已持有的股票不重复买；可以买零股；不算佣金。
  卖：收盘比买价跌超过止损（A0 8%、A3 / A4 15%）→ 那天收盘卖；A0 另有 −12% 保护单（盘中碰到就按那个价卖，开盘已低于就按开盘价）；
      否则拿 60 个交易日。结算日（config 的 end）还持有的按那天收盘价计算。
  对比：开始那天开盘把同一笔钱全买 SPY / QQQ。
文件：模拟交易/fills.json（买入记录，盘中提醒写入）、模拟交易/light.json（每天的最终灯号，报告写入）、
      模拟交易/state.json（每天重新计算的结果，早报和网站读）。卖出、净值全部按日线重新计算，所以可以重现。
用法：python tools/paper_trade.py [输出目录]          # 每日更新（daily.yml 的报告步骤里运行），最后一行输出 JSON
仅供学习，不构成投资建议。
"""
import datetime as dt
import html
import json
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import tv_scan, yahoo_chart
import news_digest as nd

# 期间和本金在 模拟交易/config.json（要延长就改 end，例如 "2027-06-30"；用户 2026-12-07 要求可以延长）
DEFAULT_CFG = dict(start="2026-12-07", end="2027-03-31", capital=2000)
START, END, CAPITAL = dt.date(2026, 12, 7), dt.date(2027, 3, 31), 2000.0


def load_cfg(out):
    global START, END, CAPITAL
    p = os.path.join(out, "模拟交易", "config.json")
    c = load(p, None)
    if c is None:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        save(p, DEFAULT_CFG)
        c = DEFAULT_CFG
    START, END, CAPITAL = dt.date.fromisoformat(c["start"]), dt.date.fromisoformat(c["end"]), float(c["capital"])
RISK = {"进攻": 0.01, "谨慎": 0.005}          # 绿灯 / 黄灯每笔最多亏账户多少；红灯（现金）不买
MAX_POS = 0.25
MIN_ORDER = 20.0
HOLD = 60
TV = "https://www.tradingview.com/chart/?symbol="
KIND = {"A0": "A0 META + RS", "BRK": "A3 放量突破", "PRE": "A4 即将突破"}
LIGHT_TXT = {"进攻": "🟢 绿灯", "谨慎": "🟡 黄灯", "现金": "🔴 红灯"}


def paths(out):
    d = os.path.join(out, "模拟交易")
    os.makedirs(d, exist_ok=True)
    return {k: os.path.join(d, f) for k, f in (("fills", "fills.json"), ("light", "light.json"), ("state", "state.json"), ("html", "tab.html"))}


def load(p, default):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save(p, obj):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def tv_link(sym, ex="", tg=False):
    url = TV + urllib.parse.quote(f"{ex}:{sym}" if ex else sym, safe=":")
    return f'<a href="{html.escape(url)}"' + ("" if tg else ' target="_blank"') + f'>{html.escape(sym)}</a>'


def current_light(out):
    """最终灯号：报告写的 light.json；没有就用 J Law 大盘历史最后一行。回传 (gate, 说明)。"""
    lj = load(paths(out)["light"], {})
    if lj.get("gate"):
        return lj["gate"], f"最终灯号 {lj.get('date', '')}"
    try:
        st = open(os.path.join(out, "大盘报告", "大盘历史.csv"), encoding="utf-8-sig").read().strip().splitlines()[-1].split(",")[1]
        return {"🟢": "进攻", "🟡": "谨慎", "🔴": "现金"}.get(st[:1]), "J Law 大盘灯"
    except (OSError, IndexError):
        return None, "没有灯号"


def save_light(out, gate, date):
    """报告每天写入最终灯号（jlaw_daily_report.py 调用）。"""
    if gate:
        save(paths(out)["light"], dict(gate=gate, date=str(date)))


# ---------------- 盘中：提醒触发时买入 ----------------
def buy(out, hits, now_et, save_it=True):
    """intraday_alerts.py 在发出提醒后调用。hits = [(pending 项, 触发的K线 dict)]。回传给 Telegram 的文字行。"""
    load_cfg(out)
    if not (START <= now_et.date() <= END):
        return []
    P = paths(out)
    fills = load(P["fills"], [])
    st = load(P["state"], {})
    gate, why_gate = current_light(out)
    asof = st.get("asof", "0000")
    new = [f for f in fills if f.get("shares") and f["date"] > asof]          # 上次每日计算之后的买入
    held = {p["sym"] for p in st.get("open", [])} | {f["sym"] for f in new}
    cash = st.get("cash", CAPITAL) - sum(f["cost"] for f in new)
    equity = st.get("equity", CAPITAL)
    msgs = []
    for p, b in hits:
        rec = dict(sym=p["sym"], ex=p.get("ex", ""), kind=p["kind"], sig=p.get("sig"), date=str(now_et.date()),
                   time=f"{b['end']:%H:%M}" if hasattr(b.get("end"), "strftime") else f"{now_et:%H:%M}",
                   price=round(float(b["c"]), 4), stop_pct=p["stop_pct"], hard_pct=p.get("hard_pct"), light=gate, why=b.get("why", ""))
        if any(f["sym"] == rec["sym"] and f["date"] == rec["date"] for f in fills):
            continue
        if rec["sym"] in held:
            rec.update(shares=0, cost=0, skip="已经持有")
        elif gate not in RISK:
            rec.update(shares=0, cost=0, skip=f"{LIGHT_TXT.get(gate, '没有灯号')}：只观察，不买")
        else:
            size = min(equity * RISK[gate] / p["stop_pct"], equity * MAX_POS, cash)
            if size < MIN_ORDER:
                rec.update(shares=0, cost=0, skip=f"现金不够（剩 ${cash:,.0f}）")
            else:
                sh = round(size / rec["price"], 4)
                rec.update(shares=sh, cost=round(sh * rec["price"], 2))
                cash -= rec["cost"]
                held.add(rec["sym"])
        fills.append(rec)
        if rec["shares"]:
            msgs.append(f"💼 模拟账户：买入 {rec['sym']} {rec['shares']:g} 股 × {rec['price']:.2f} = <b>${rec['cost']:,.0f}</b>"
                        f"（{LIGHT_TXT[gate]}，每笔最多亏账户 {RISK[gate] * 100:g}%）")
        else:
            msgs.append(f"💼 模拟账户：{rec['sym']} 没买（{rec['skip']}）")
    if save_it:
        save(P["fills"], fills)
    return msgs


# ---------------- 每日：按日线重新计算 ----------------
def daily_bars(sym):
    bars, meta = yahoo_chart(sym.replace(".", "-"), "6mo", "1d")
    now_et = nd.to_et(dt.datetime.now(dt.timezone.utc))
    out = {}
    for b in bars:
        d = nd.to_et(dt.datetime.fromtimestamp(b["t"], dt.timezone.utc)).date()
        if d == now_et.date() and now_et.time() < dt.time(16, 0):
            continue                      # 今天还没收盘的那一根不用
        out[d] = b
    return out


def simulate(fills, bars, days):
    """逐日模拟。回传 (每日净值, 已平仓, 持仓, 现金)。"""
    cash, pos, closed, curve = CAPITAL, [], [], []
    buys = sorted((f for f in fills if f.get("shares")), key=lambda f: (f["date"], f["time"]))
    for d in days:
        for f in [f for f in buys if f["date"] == str(d)]:
            cash -= f["cost"]
            pos.append(dict(f, held=0))
        keep = []
        for p in pos:
            b = bars.get(p["sym"], {}).get(d)
            if not b:
                keep.append(p)
                continue
            first_day = p["date"] == str(d)
            p["held"] += 0 if first_day else 1
            sell = None
            if p.get("hard_pct") and not first_day:
                hard = p["price"] * (1 - p["hard_pct"])
                if b["o"] <= hard:
                    sell = (b["o"], f"开盘已低于 −{p['hard_pct'] * 100:.0f}% 保护单，按开盘价卖")
                elif b["l"] <= hard:
                    sell = (hard, f"盘中碰到 −{p['hard_pct'] * 100:.0f}% 保护单")
            if not sell and b["c"] <= p["price"] * (1 - p["stop_pct"]):
                sell = (b["c"], f"收盘跌超过 {p['stop_pct'] * 100:.0f}%，收盘卖")
            if not sell and p["held"] >= HOLD:
                sell = (b["c"], f"拿满 {HOLD} 个交易日")
            if sell:
                px, why = sell
                cash += p["shares"] * px
                closed.append(dict(p, exit_date=str(d), exit=round(px, 4), why_exit=why,
                                   pnl=round(p["shares"] * (px - p["price"]), 2), ret=px / p["price"] - 1))
            else:
                p["last"] = b["c"]
                keep.append(p)
        pos = keep
        eq = cash + sum(p["shares"] * (p.get("last") or p["price"]) for p in pos)
        curve.append(dict(d=str(d), eq=round(eq, 2), cash=round(cash, 2), n=len(pos)))
    return curve, closed, pos, cash


def svg_chart(curve, bench):
    """账户 vs SPY vs QQQ（% 变化）的小折线图。"""
    if len(curve) < 2:
        return '<div class="pt-mut">至少要 2 个交易日才画图。</div>'
    series = [("模拟账户", "#2563eb", [c["eq"] / CAPITAL - 1 for c in curve])] + [
        (k, col, [bench[k][c["d"]] / CAPITAL - 1 for c in curve]) for k, col in (("SPY", "#9ca3af"), ("QQQ", "#f59e0b")) if k in bench]
    vals = [v for _, _, s in series for v in s] + [0]
    lo, hi = min(vals), max(vals)
    if hi - lo < 0.01:
        lo, hi = lo - 0.005, hi + 0.005
    W, H, L, R, T, B = 640, 220, 44, 12, 12, 26
    x = lambda i: L + i * (W - L - R) / (len(curve) - 1)
    y = lambda v: T + (hi - v) * (H - T - B) / (hi - lo)
    g = f'<line x1="{L}" x2="{W - R}" y1="{y(0):.1f}" y2="{y(0):.1f}" stroke="#d1d5db" stroke-dasharray="4 3"/>'
    for v in (lo, hi):
        g += f'<text x="{L - 6}" y="{y(v) + 4:.1f}" text-anchor="end" font-size="11" fill="#6b7280">{v * 100:+.1f}%</text>'
    for i in sorted({0, len(curve) - 1, (len(curve) - 1) // 2}):
        g += f'<text x="{x(i):.1f}" y="{H - 8}" text-anchor="middle" font-size="11" fill="#6b7280">{curve[i]["d"][5:]}</text>'
    for name, col, s in series:
        pts = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(s))
        g += f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="{2.6 if name == "模拟账户" else 1.8}"/>'
    leg = "".join(f'<span style="margin-right:14px"><i style="display:inline-block;width:14px;height:3px;background:{c};vertical-align:middle;margin-right:5px"></i>{n} {s[-1] * 100:+.2f}%</span>'
                  for n, c, s in series)
    return f'<svg viewBox="0 0 {W} {H}" style="width:100%;height:auto;display:block">{g}</svg><div class="pt-leg">{leg}</div>'


CSS = """<style>
.pt-kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin:10px 0 14px}
.pt-k{background:#fff;border:1px solid #e5e7eb;border-radius:12px;padding:10px 12px;box-shadow:0 1px 2px rgba(0,0,0,.04)}
.pt-k b{display:block;font-size:21px;margin-top:2px}.pt-k span{font-size:12px;color:#6b7280}
.pt-hero{border-radius:14px;padding:14px 16px;color:#fff;margin:6px 0 4px;background:linear-gradient(135deg,#1e3a8a,#2563eb)}
.pt-hero .big{font-size:30px;font-weight:800;letter-spacing:.3px}.pt-hero .s{opacity:.9;font-size:13.5px}
.pt-card{background:#fff;border:1px solid #e5e7eb;border-radius:12px;padding:12px 14px;margin:12px 0}
.pt-t{width:100%;border-collapse:collapse;font-size:13.5px}.pt-t th,.pt-t td{padding:6px 7px;border-bottom:1px solid #f0f1f3;text-align:right;white-space:nowrap}
.pt-t th{color:#6b7280;font-weight:600;font-size:12px}.pt-t th:first-child,.pt-t td:first-child{text-align:left}
.pt-wrap{overflow-x:auto}.pt-mut{color:#6b7280;font-size:12.5px}.pt-leg{font-size:12.5px;margin-top:4px}
.pt-up{color:#15803d;font-weight:600}.pt-dn{color:#b91c1c;font-weight:600}
.pt-tag{display:inline-block;font-size:11.5px;padding:1px 7px;border-radius:9px;background:#eef2ff;color:#3730a3}
</style>"""


def cls(x):
    return "pt-up" if x > 0 else "pt-dn" if x < 0 else ""


def money(x, sign=True):
    return f"{'+' if sign and x > 0 else '−' if x < 0 else ''}${abs(x):,.2f}"


def monthly(st):
    """每月最后一个交易日的成绩（12-31 就是原本要看的「月底」）。"""
    last = {}
    for c in st["curve"]:
        last[c["d"][:7]] = c
    rows = ""
    for m, c in last.items():
        r = c["eq"] / CAPITAL - 1
        b = {k: st["bench_curve"][k][c["d"]] / CAPITAL - 1 for k in st["bench_curve"] if c["d"] in st["bench_curve"][k]}
        diff = (r - b["SPY"]) * 100 if "SPY" in b else None
        rows += (f'<tr><td>{c["d"]}</td><td>${c["eq"]:,.2f}</td><td class="{cls(r)}">{r * 100:+.2f}%</td>'
                 + "".join(f'<td class="{cls(b[k])}">{b[k] * 100:+.2f}%</td>' if k in b else "<td>—</td>" for k in ("SPY", "QQQ"))
                 + (f'<td class="{cls(diff)}">{diff:+.2f}</td>' if diff is not None else "<td>—</td>") + "</tr>")
    if not rows:
        return ""
    return ('<h3>🗓 每月成绩（从开始累计到那个月最后一个交易日）</h3><div class="pt-card pt-wrap"><table class="pt-t">'
            '<tr><th>日期</th><th>账户净值</th><th>账户</th><th>全买 SPY</th><th>全买 QQQ</th><th>比 SPY（百分点）</th></tr>' + rows + "</table></div>")


def build_html(st):
    eq, ret = st["equity"], st["ret"]
    spy, qqq = st["bench_ret"].get("SPY"), st["bench_ret"].get("QQQ")
    day = st["asof"]
    status = "✅ 模拟已结束（结算）" if st["finished"] else ("⏳ 等待开始" if not st["days"] else f"进行中 · 第 {st['days']} 个交易日")
    vs = ""
    if spy is not None:
        d = (ret - spy) * 100
        vs = f"比同期全买 SPY {'多' if d >= 0 else '少'} {abs(d):.2f} 个百分点（每 $1 万约 {'多' if d >= 0 else '少'} ${abs(d) * 100:,.0f}）"
    H = [CSS, f'<div class="pt-hero"><div class="s">💼 ${CAPITAL:,.0f} 模拟账户 · {START:%Y-%m-%d} → {END:%Y-%m-%d} · {status}</div>'
              f'<div class="big">${eq:,.2f} <span style="font-size:18px">{ret * 100:+.2f}%</span></div>'
              f'<div class="s">{vs or "还没有可比较的数据"}</div></div>']
    win = [t for t in st["closed"] if t["pnl"] > 0]
    H.append('<div class="pt-kpis">' + "".join(f'<div class="pt-k"><span>{a}</span><b class="{c}">{b}</b></div>' for a, b, c in (
        ("账户盈亏", money(eq - CAPITAL), cls(eq - CAPITAL)),
        ("同期全买 SPY", f"{spy * 100:+.2f}%" if spy is not None else "—", cls(spy or 0)),
        ("同期全买 QQQ", f"{qqq * 100:+.2f}%" if qqq is not None else "—", cls(qqq or 0)),
        ("现金 / 持股", f"${st['cash']:,.0f} / {len(st['open'])} 只", ""),
        ("已平仓（赚 / 亏）", f"{len(st['closed'])}（{len(win)} / {len(st['closed']) - len(win)}）", ""),
        ("提醒但没买", f"{len(st['skipped'])} 次", ""))) + "</div>")
    H.append(monthly(st))
    H.append(f'<h3>📈 账户走势（对比同一天开盘全买 SPY / QQQ）</h3><div class="pt-card">{svg_chart(st["curve"], st["bench_curve"])}</div>')

    rows = "".join(f'<tr><td>{tv_link(p["sym"], p["ex"])} <span class="pt-tag">{KIND.get(p["kind"], p["kind"])}</span></td><td>{p["date"][5:]} {p["time"]}</td>'
                   f'<td>{p["shares"]:g}</td><td>{p["price"]:.2f}</td><td>{p["last"]:.2f}</td><td class="{cls(p["ret"])}">{p["ret"] * 100:+.1f}%</td>'
                   f'<td class="{cls(p["pnl"])}">{money(p["pnl"])}</td><td>{p["stop"]:.2f}</td></tr>' for p in st["open"])
    H.append('<h3>📂 现在持有</h3><div class="pt-card pt-wrap">' + (
        f'<table class="pt-t"><tr><th>股票</th><th>买入（美东）</th><th>股数</th><th>买价</th><th>最新收盘</th><th>涨跌</th><th>盈亏</th><th>收盘跌破就卖</th></tr>{rows}</table>'
        if rows else '<div class="pt-mut">目前没有持股（等盘中买点提醒）。</div>') + "</div>")

    rows = "".join(f'<tr><td>{tv_link(t["sym"], t["ex"])} <span class="pt-tag">{KIND.get(t["kind"], t["kind"])}</span></td><td>{t["date"][5:]} → {t["exit_date"][5:]}</td>'
                   f'<td>{t["price"]:.2f} → {t["exit"]:.2f}</td><td class="{cls(t["ret"])}">{t["ret"] * 100:+.1f}%</td><td class="{cls(t["pnl"])}">{money(t["pnl"])}</td>'
                   f'<td style="text-align:left">{html.escape(t["why_exit"])}</td></tr>' for t in reversed(st["closed"]))
    H.append('<h3>✅ 已卖出</h3><div class="pt-card pt-wrap">' + (
        f'<table class="pt-t"><tr><th>股票</th><th>买 → 卖</th><th>价格</th><th>涨跌</th><th>盈亏</th><th>原因</th></tr>{rows}</table>'
        if rows else '<div class="pt-mut">还没有卖出。</div>') + "</div>")

    if st["skipped"]:
        rows = "".join(f'<tr><td>{tv_link(f["sym"], f["ex"])} <span class="pt-tag">{KIND.get(f["kind"], f["kind"])}</span></td><td>{f["date"][5:]} {f["time"]}</td>'
                       f'<td>{f["price"]:.2f}</td><td style="text-align:left">{html.escape(f["skip"])}</td></tr>' for f in reversed(st["skipped"]))
        H.append('<details class="fold"><summary>🚫 有提醒但没买（' + str(len(st["skipped"])) + ' 次）</summary><div class="pt-wrap">'
                 f'<table class="pt-t"><tr><th>股票</th><th>提醒（美东）</th><th>提醒价</th><th>原因</th></tr>{rows}</table></div></details>')

    H.append('<details class="fold"><summary>📜 模拟规则（照网站已有的规则，不另外挑股）</summary><ul style="line-height:1.75">'
             f'<li>本金 <b>${CAPITAL:,.0f}</b>，{START:%Y-%m-%d} 开始，{END:%Y-%m-%d} 收盘结算（可以延长：改 <code>模拟交易/config.json</code> 的 end）；可以买零股，不算佣金，现金不计利息。</li>'
             '<li><b>买</b>：只在「盘中买点提醒」发出时买（每日选股 A0 META + RS、A3 放量突破、A4 即将突破），用提醒里的买点价。</li>'
             '<li><b>多少</b>：最终灯号🟢 每笔最多亏账户 1%、🟡 0.5%、🔴 不买。仓位 = 账户 × 风险 ÷ 止损幅度（A0 止损 8% → 约 12.5%；A3 / A4 止损 15% → 约 6.7%），单只最多 25%，不超过现金；已持有的不重复买。</li>'
             '<li><b>卖</b>：收盘比买价跌超过止损（A0 8%、A3 / A4 15%）就在那天收盘卖；A0 另挂 −12% 保护单（盘中碰到就卖）；否则拿 60 个交易日。结算日还持有的按那天收盘计算。</li>'
             f'<li><b>对比</b>：同一笔钱在 {START:%m-%d} 开盘全买 SPY 或 QQQ 一直拿着。</li>'
             '<li>⚠ 期间短、可能只有几笔交易，<b>结果主要看运气，不能证明策略有效或无效</b>；回测（几千笔）才是比较可靠的证据。这里是看「真实执行时会不会出问题」：提醒有没有准时、买点价买不买得到、止损会不会太常碰到。</li></ul></details>')
    chk = "".join(f'<li>{"✔" if c["ok"] else "⚠"} {html.escape(c["name"])}：{html.escape(c["detail"])}</li>' for c in st["checks"])
    H.append(f'<details class="fold"><summary>🔎 数据核对</summary><ul>{chk}</ul></details>')
    H.append('<div class="pt-mut">模拟交易，不是真钱；仅供学习，不构成投资建议。</div>')
    return "".join(H)


def update(out):
    load_cfg(out)
    P = paths(out)
    fills = load(P["fills"], [])
    syms = sorted({f["sym"] for f in fills if f.get("shares")})
    bars, checks = {}, []
    for s in ["SPY", "QQQ"] + syms:
        try:
            bars[s] = daily_bars(s)
        except Exception as e:
            checks.append(dict(name=f"{s} 日线", ok=False, detail=f"Yahoo 取不到（{type(e).__name__}）", critical=False))
    spy = bars.get("SPY", {})
    days = [d for d in sorted(spy) if START <= d <= END]
    curve, closed, pos, cash = simulate(fills, bars, days)
    bench_curve, bench_ret = {}, {}
    for k in ("SPY", "QQQ"):
        if days and all(d in bars.get(k, {}) for d in days):
            sh = CAPITAL / bars[k][days[0]]["o"]
            bench_curve[k] = {str(d): sh * bars[k][d]["c"] for d in days}
            bench_ret[k] = bench_curve[k][str(days[-1])] / CAPITAL - 1
    equity = curve[-1]["eq"] if curve else CAPITAL
    for p in pos:
        p["last"] = p.get("last") or p["price"]
        p["ret"] = p["last"] / p["price"] - 1
        p["pnl"] = round(p["shares"] * (p["last"] - p["price"]), 2)
        p["stop"] = p["price"] * (1 - p["stop_pct"])

    # 核对：买价要在那天日线的最高最低之间；持股最新收盘 Yahoo vs TradingView
    for f in fills:
        b = bars.get(f["sym"], {}).get(dt.date.fromisoformat(f["date"])) if f.get("shares") else None
        if b:
            ok = b["l"] * 0.995 <= f["price"] <= b["h"] * 1.005
            checks.append(dict(name=f"{f['sym']} 买价", ok=ok, critical=False,
                               detail=f"{f['date']} 买价 {f['price']:.2f}，当天日线 {b['l']:.2f}–{b['h']:.2f}" + ("" if ok else "（买价不在当天范围内）")))
    if pos:
        try:
            rows = tv_scan({"symbols": {"tickers": [f"{p['ex']}:{p['sym']}" if p["ex"] else p["sym"] for p in pos]}, "columns": ["name", "close"]})
            tvp = {r["d"][0]: r["d"][1] for r in rows}
            for p in pos:
                t = tvp.get(p["sym"])
                ok = bool(t) and abs(t / p["last"] - 1) <= 0.01
                checks.append(dict(name=f"{p['sym']} 收盘", ok=ok, critical=False,
                                   detail=f"Yahoo {p['last']:.2f} vs TradingView {t:.2f}" if t else "TradingView 取不到"))
        except Exception as e:
            checks.append(dict(name="TradingView 现价", ok=False, detail=f"取不到（{type(e).__name__}）", critical=False))
    if not checks:
        checks.append(dict(name="模拟交易", ok=True, detail="还没有交易，SPY / QQQ 日线取得", critical=False))

    asof = str(days[-1]) if days else str(START)
    st = dict(asof=asof, days=len(days), finished=bool(days) and days[-1] >= END, cash=round(cash, 2), equity=round(equity, 2),
              ret=equity / CAPITAL - 1, bench_ret=bench_ret, bench_curve=bench_curve, curve=curve, closed=closed, open=pos,
              skipped=[f for f in fills if not f.get("shares")], checks=checks)
    save(P["state"], st)
    with open(P["html"], "w", encoding="utf-8") as f:
        f.write(build_html(st))
    sub = f"{st['ret'] * 100:+.1f}%" + (f" · SPY {bench_ret['SPY'] * 100:+.1f}%" if "SPY" in bench_ret else "")
    return dict(html=P["html"], sub=sub, date=asof, checks=checks)


def telegram_lines(out):
    """早报里的「模拟账户」一段（morning_brief.py 调用）。没有结果回传 []。"""
    load_cfg(out)
    st = load(paths(out)["state"], None)
    if not st or not st.get("days"):
        return []
    eq, ret, spy = st["equity"], st["ret"], st["bench_ret"].get("SPY")
    dot = "🟢" if ret > 0 else "🔴" if ret < 0 else "⚪"
    L = [f"{dot} 净值 <b>${eq:,.2f}</b>（<b>{ret * 100:+.2f}%</b>）"
         + (f" · SPY {spy * 100:+.2f}%" if spy is not None else "")
         + (f" · QQQ {st['bench_ret']['QQQ'] * 100:+.2f}%" if "QQQ" in st["bench_ret"] else "")]
    if spy is not None:
        d = (ret - spy) * 100
        L.append(f"↳ 比全买 SPY {'多' if d >= 0 else '少'} {abs(d):.2f} 个百分点（每 $1 万约 ${abs(d) * 100:,.0f}）")
    for p in st["open"]:
        L.append(f"• 持有 {tv_link(p['sym'], p['ex'], True)} {p['ret'] * 100:+.1f}%（{money(p['pnl'])}）· 收盘跌破 {p['stop']:.2f} 就卖")
    for t in st["closed"]:
        if t["exit_date"] == st["asof"]:
            L.append(f"• 卖出 {tv_link(t['sym'], t['ex'], True)} {t['ret'] * 100:+.1f}%（{money(t['pnl'])}）· {t['why_exit']}")
    for f in st["skipped"]:
        if f["date"] == st["asof"]:
            L.append(f"• {tv_link(f['sym'], f['ex'], True)} 有提醒没买：{f['skip']}")
    if not st["open"] and not st["closed"]:
        L.append("• 还没有交易（等盘中买点提醒，红灯不买）")
    tag = "已结算" if st["finished"] else f"第 {st['days']} 个交易日"
    return [f"💼 ${CAPITAL:,.0f} 模拟账户（{START:%m-%d} 起 · {tag} · 截至 {st['asof'][5:]} 收盘）", *L]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    print(json.dumps(update(a[0] if a else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), ensure_ascii=False, default=str))
