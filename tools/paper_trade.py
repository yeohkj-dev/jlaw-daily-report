"""模拟交易（Paper trading）：$2,000 模拟账户，照用户「交易系统总结」的 ⭐ 最终答案买卖，看这个系统在真实行情里的表现。

用户 2026-12-07 要求从 2026-12-07 开始（期间在 模拟交易/config.json，可以延长）。
2026-12-10 用户指出第一版没有照推荐的系统（第一版用盘中提醒 + 风险仓位、闲钱放现金），改成完全照 ⭐ 最终答案（交易系统总结 第 0 / 8d / 8g 节）：
  闲钱：开始那天开盘把全部钱买 QQQM；没有持股的钱一直放 QQQM（卖股票的钱同一时间买回 QQQM）。
  买：每日选股「A0 ⭐ 回测最佳」名单（META 就绪 + RS Rating ≥ 90），名单那天 SPY 在 200 天线上面才买；
      下一个交易日开盘买，每只用账户净值的 12.5%（前一天收盘的净值），最多 8 只，钱从 QQQM 卖出来（同一个开盘价）；
      已持有的不重买；名单按 RS 由高到低，满 8 只或 QQQM 不够就停。可以买零股；不算佣金。
  卖：买了马上挂 −12% 保护单（盘中碰到按那个价卖；开盘已低于按开盘价卖）；
      收盘比买价低 8% 以上 → 下一个交易日开盘卖；没被止损就拿满 60 个交易日（买入那天算第 1 天）那天收盘卖。
      财报照拿；卖出的钱放回 QQQM。（「涨到 +24% 后止损提到买价」是可选，回测结果一样，这里不用。）
  对比：开始那天开盘把同一笔钱全买 QQQM 一直拿着（系统要赢的对象），以及全买 SPY。
资料：名单和 SPY 200 天线都读仓库里每天的 每日选股/<日期>.md（网站给用户看的同一份），价格用 Yahoo 日线，每天从头重算，可以重现。
用法：python tools/paper_trade.py [输出目录]          # 每日更新（daily.yml 的报告步骤里运行），最后一行输出 JSON
仅供学习，不构成投资建议。
"""
import datetime as dt
import glob
import html
import json
import os
import re
import csv
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import tv_scan, yahoo_chart
import news_digest as nd

DEFAULT_CFG = dict(start="2026-12-07", end="2027-03-31", capital=2000)
START, END, CAPITAL = dt.date(2026, 12, 7), dt.date(2027, 3, 31), 2000.0
SLOT = 0.125            # 每只用账户 12.5%
MAX_N = 8               # 最多 8 只
STOP = 0.08             # 收盘跌 8% → 下一个开盘卖
HARD = 0.12             # −12% 保护单
HOLD = 60               # 拿 60 个交易日
MIN_ORDER = 20.0
BASE = "QQQM"           # 闲钱放这里
TV = "https://www.tradingview.com/chart/?symbol="
GMT8 = dt.timezone(dt.timedelta(hours=8))
WK = "一二三四五六日"
CSV_URL = "https://github.com/yeohkj-dev/jlaw-daily-report/blob/main/" + urllib.parse.quote("模拟交易/orders.csv")


def okey(o):
    return (o["d"], o["t"], o["side"], o["sym"], o["why"])


def dlabel(d):
    d = dt.date.fromisoformat(d) if isinstance(d, str) else d
    return f"{d:%Y-%m-%d}（周{WK[d.weekday()]}）"


def load(p, default):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save(p, obj):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def load_cfg(out):
    global START, END, CAPITAL
    p = os.path.join(out, "模拟交易", "config.json")
    c = load(p, None)
    if c is None:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        save(p, DEFAULT_CFG)
        c = DEFAULT_CFG
    START, END, CAPITAL = dt.date.fromisoformat(c["start"]), dt.date.fromisoformat(c["end"]), float(c["capital"])


def paths(out):
    d = os.path.join(out, "模拟交易")
    os.makedirs(d, exist_ok=True)
    return {k: os.path.join(d, f) for k, f in (("state", "state.json"), ("html", "tab.html"),
                                                ("orders", "orders.json"), ("csv", "orders.csv"))}


EXCH = {}


def tv_link(sym, tg=False):
    ex = EXCH.get(sym, "")
    url = TV + urllib.parse.quote(f"{ex}:{sym}" if ex else sym, safe=":")
    return f'<a href="{html.escape(url)}"' + ("" if tg else ' target="_blank"') + f'>{html.escape(sym)}</a>'


# ---------------- 名单：每日选股/<日期>.md 的 A0 段 ----------------
def a0_lists(out):
    """{数据日期（美股收盘日）: dict(spy_up=True/False/None, rows=[(代码, RS, 收盘)], file=文件名)}"""
    res = {}
    for f in sorted(glob.glob(os.path.join(out, "每日选股", "20??-??-??.md"))):
        s = open(f, encoding="utf-8").read()
        # 文件名是「跑报告那天」，手动补跑时会比数据晚一天（例：2026-12-01.md 是 11-30 收盘的数据），所以用页头的「大盘报告日期」
        m = re.search(r"大盘报告日期 (\d{4}-\d\d-\d\d)", s)
        d = dt.date.fromisoformat(m.group(1) if m else os.path.basename(f)[:10])
        m = re.search(r"## A0\..*?(?=\n## )", s, re.S)
        if not m:
            continue
        sec = m.group(0)
        rows = []
        for line in sec.splitlines():
            c = [x.strip() for x in line.strip().strip("|").split("|")]
            if len(c) >= 3 and re.fullmatch(r"[A-Z][A-Z0-9.\-]*", c[0]) and c[1].isdigit():
                rows.append((c[0], int(c[1]), float(c[2])))
        up = True if "SPY 在 200 天线上面" in sec else False if "SPY 跌破 200 天线" in sec else None
        res[d] = dict(spy_up=up, rows=rows, file=os.path.basename(f))
    return res


# ---------------- 价格 ----------------
def daily_bars(sym, rng="6mo"):
    bars, meta = yahoo_chart(sym.replace(".", "-"), rng, "1d")
    now_et = nd.to_et(dt.datetime.now(dt.timezone.utc))
    out = {}
    for b in bars:
        d = nd.to_et(dt.datetime.fromtimestamp(b["t"], dt.timezone.utc)).date()
        if d == now_et.date() and now_et.time() < dt.time(16, 0):
            continue                      # 今天还没收盘的那一根不用
        if b.get("o") and b.get("c"):
            out[d] = b
    return out


# ---------------- 模拟 ----------------
def simulate(days, lists, bars):
    """逐日模拟。回传 dict(curve, closed, open, base_sh, log, pending_sell)。"""
    base = bars[BASE]
    base_sh = 0.0
    pos, closed, curve, log, orders = [], [], [], [], []

    def od(d, when, side, sym, sh, px, why, **kw):
        """订单记录：每一笔买卖（含 QQQM 换钱），按发生顺序。"""
        orders.append(dict(d=str(d), t=when, side=side, sym=sym, sh=round(sh, 4), px=round(px, 4),
                           amt=round(sh * px, 2), why=why, **kw))
    sell_next = []                        # 昨天收盘跌破 −8%，今天开盘卖
    prev_eq = CAPITAL
    all_days = sorted(base)

    def prev_day(d):
        k = all_days.index(d)
        return all_days[k - 1] if k else None

    for i, d in enumerate(days):
        o_base, c_base = base[d]["o"], base[d]["c"]
        if i == 0:
            base_sh = CAPITAL / o_base
            log.append(dict(d=str(d), what=f"开盘用 ${CAPITAL:,.0f} 买 {base_sh:.4f} 股 {BASE} × {o_base:.2f}"))
            od(d, "开盘", "买", BASE, base_sh, o_base, "开始：全部本金买闲钱")
        # 1) 开盘：昨天收盘跌破 −8% 的卖掉；开盘已低于 −12% 的也卖
        keep = []
        for p in pos:
            b = bars.get(p["sym"], {}).get(d)
            if not b:
                keep.append(p)
                continue
            why = None
            if p["sym"] in sell_next:
                why = f"前一天收盘跌破 −{STOP * 100:.0f}%，开盘卖"
            elif b["o"] <= p["price"] * (1 - HARD):
                why = f"开盘已低于 −{HARD * 100:.0f}% 保护单，按开盘价卖"
            if why:
                base_sh += p["shares"] * b["o"] / o_base
                closed.append(dict(p, exit_date=str(d), exit=round(b["o"], 4), why_exit=why,
                                   pnl=round(p["shares"] * (b["o"] - p["price"]), 2), ret=b["o"] / p["price"] - 1))
                od(d, "开盘", "卖", p["sym"], p["shares"], b["o"], why, pnl=closed[-1]["pnl"], ret=round(closed[-1]["ret"], 4), buy=p["date"])
                od(d, "开盘", "买", BASE, p["shares"] * b["o"] / o_base, o_base, f"卖 {p['sym']} 的钱放回 {BASE}")
            else:
                keep.append(p)
        pos, sell_next = keep, []
        # 2) 开盘：前一个交易日的 A0 名单
        L = prev_day(d)
        lst = lists.get(L) if L else None
        if lst is None:
            log.append(dict(d=str(d), what=f"没有 {L} 的每日选股名单（报告那天没跑），今天不买"))
        elif lst["rows"] and lst["spy_up"] is not True:
            log.append(dict(d=str(d), what=f"{L} 名单 {len(lst['rows'])} 只（{'、'.join(r[0] for r in lst['rows'])}），"
                                            f"但 SPY 在 200 天线下面 → 不买新的", syms=[r[0] for r in lst["rows"]]))
        elif lst["rows"]:
            for sym, rs, _ in sorted(lst["rows"], key=lambda r: -r[1]):
                b = bars.get(sym, {}).get(d)
                if any(p["sym"] == sym for p in pos):
                    log.append(dict(d=str(d), what=f"{sym} 已经持有，不重买", syms=[sym]))
                    continue
                if len(pos) >= MAX_N:
                    log.append(dict(d=str(d), what=f"{sym} 没买：已经有 {MAX_N} 只", syms=[sym]))
                    continue
                if not b:
                    log.append(dict(d=str(d), what=f"{sym} 没买：Yahoo 没有这天的日线", syms=[sym]))
                    continue
                amt = min(prev_eq * SLOT, base_sh * o_base)
                if amt < MIN_ORDER:
                    log.append(dict(d=str(d), what=f"{sym} 没买：{BASE} 只剩 ${base_sh * o_base:,.0f}", syms=[sym]))
                    continue
                base_sh -= amt / o_base
                sh = round(amt / b["o"], 4)
                od(d, "开盘", "卖", BASE, amt / o_base, o_base, f"出钱买 {sym}")
                od(d, "开盘", "买", sym, sh, b["o"], f"{L:%m-%d} A0 名单（RS {rs}），SPY 在 200 天线上面")
                pos.append(dict(sym=sym, rs=rs, sig=str(L), date=str(d), price=round(b["o"], 4), shares=sh,
                                cost=round(sh * b["o"], 2), held=0))
                log.append(dict(d=str(d), what=f"买 {sym}（RS {rs}）{sh:g} 股 × {b['o']:.2f} = ${sh * b['o']:,.0f}，"
                                                f"卖 {amt / o_base:.4f} 股 {BASE} 出钱", syms=[sym]))
        # 3) 盘中 −12% 保护单；收盘：拿满 60 天卖，跌破 −8% 记下明天开盘卖
        keep = []
        for p in pos:
            b = bars.get(p["sym"], {}).get(d)
            if not b:
                keep.append(p)
                continue
            p["held"] += 1
            hard = p["price"] * (1 - HARD)
            if b["l"] <= hard:
                base_sh += p["shares"] * hard / c_base       # 保护单的钱当天收盘买回 QQQM
                closed.append(dict(p, exit_date=str(d), exit=round(hard, 4), why_exit=f"盘中碰到 −{HARD * 100:.0f}% 保护单",
                                   pnl=round(p["shares"] * (hard - p["price"]), 2), ret=-HARD))
                od(d, "盘中", "卖", p["sym"], p["shares"], hard, closed[-1]["why_exit"], pnl=closed[-1]["pnl"], ret=-HARD, buy=p["date"])
                od(d, "收盘", "买", BASE, p["shares"] * hard / c_base, c_base, f"卖 {p['sym']} 的钱放回 {BASE}")
                continue
            p["last"] = b["c"]
            if p["held"] >= HOLD:
                base_sh += p["shares"] * b["c"] / c_base
                closed.append(dict(p, exit_date=str(d), exit=round(b["c"], 4), why_exit=f"拿满 {HOLD} 个交易日，收盘卖",
                                   pnl=round(p["shares"] * (b["c"] - p["price"]), 2), ret=b["c"] / p["price"] - 1))
                od(d, "收盘", "卖", p["sym"], p["shares"], b["c"], closed[-1]["why_exit"], pnl=closed[-1]["pnl"], ret=round(closed[-1]["ret"], 4), buy=p["date"])
                od(d, "收盘", "买", BASE, p["shares"] * b["c"] / c_base, c_base, f"卖 {p['sym']} 的钱放回 {BASE}")
                continue
            if b["c"] <= p["price"] * (1 - STOP):
                sell_next.append(p["sym"])
            keep.append(p)
        pos = keep
        eq = base_sh * c_base + sum(p["shares"] * p.get("last", p["price"]) for p in pos)
        curve.append(dict(d=str(d), eq=round(eq, 2), base=round(base_sh * c_base, 2), n=len(pos)))
        prev_eq = eq
    return dict(curve=curve, closed=closed, open=pos, base_sh=base_sh, log=log, sell_next=sell_next, orders=orders)


# ---------------- 网页 ----------------
def svg_chart(curve, bench):
    if len(curve) < 2:
        return '<div class="pt-mut">至少要 2 个交易日才画图。</div>'
    series = [("模拟账户", "#2563eb", [c["eq"] / CAPITAL - 1 for c in curve])] + [
        (f"全拿 {k}", col, [bench[k][c["d"]] / CAPITAL - 1 for c in curve]) for k, col in ((BASE, "#f59e0b"), ("SPY", "#9ca3af")) if k in bench]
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
.pt-next{background:#fff7e6;border-left:4px solid #f59e0b;border-radius:8px;padding:9px 12px;margin:10px 0;font-size:14px;line-height:1.6}
.pt-log{font-size:13px;line-height:1.7;margin:0;padding-left:18px}
.pt-date{display:flex;flex-wrap:wrap;gap:6px 16px;background:#eef2ff;border:1px solid #c7d2fe;border-radius:10px;padding:8px 12px;margin:8px 0;font-size:13.5px}
.pt-date b{color:#1e3a8a}
.pt-ctl{display:flex;flex-wrap:wrap;gap:8px 14px;align-items:center;font-size:13px;margin-bottom:8px}
.pt-ctl select{font-size:13px;padding:3px 6px;border-radius:6px;border:1px solid #d1d5db}
.pt-t tr.pt-day td{background:#f8fafc;font-weight:600;color:#374151;text-align:left}
.pt-t tr.pt-b td{color:#6b7280}.pt-buy{color:#1d4ed8;font-weight:600}.pt-sell{color:#c2410c;font-weight:600}
</style>"""


def cls(x):
    return "pt-up" if x > 0 else "pt-dn" if x < 0 else ""


def money(x, sign=True):
    return f"{'+' if sign and x > 0 else '−' if x < 0 else ''}${abs(x):,.2f}"


def vs_text(ret, b, name):
    d = (ret - b) * 100
    return f"比全拿 {name} {'多' if d >= 0 else '少'} {abs(d):.2f} 个百分点（每 $1 万约{'多' if d >= 0 else '少'} ${abs(d) * 100:,.0f}）"


def monthly(st):
    last = {}
    for c in st["curve"]:
        last[c["d"][:7]] = c
    rows = ""
    for m, c in last.items():
        r = c["eq"] / CAPITAL - 1
        b = {k: st["bench_curve"][k][c["d"]] / CAPITAL - 1 for k in st["bench_curve"] if c["d"] in st["bench_curve"][k]}
        diff = (r - b[BASE]) * 100 if BASE in b else None
        rows += (f'<tr><td>{c["d"]}</td><td>${c["eq"]:,.2f}</td><td class="{cls(r)}">{r * 100:+.2f}%</td>'
                 + "".join(f'<td class="{cls(b[k])}">{b[k] * 100:+.2f}%</td>' if k in b else "<td>—</td>" for k in (BASE, "SPY"))
                 + (f'<td class="{cls(diff)}">{diff:+.2f}</td>' if diff is not None else "<td>—</td>") + "</tr>")
    if not rows:
        return ""
    return ('<h3>🗓 每月成绩（从开始累计到那个月最后一个交易日）</h3><div class="pt-card pt-wrap"><table class="pt-t">'
            f'<tr><th>日期</th><th>账户净值</th><th>账户</th><th>全拿 {BASE}</th><th>全拿 SPY</th><th>比 {BASE}（百分点）</th></tr>' + rows + "</table></div>")


def next_text(st, tg=False):
    """下一个交易日开盘要做什么（按最新一份名单和今天收盘）。回传文字 list。"""
    nx = st["next"]
    L = []
    for s in nx["sell"]:
        L.append(f"卖 {tv_link(s, tg)}（今天收盘比买价跌超过 {STOP * 100:.0f}%）")
    if nx["list_date"] is None:
        L.append("还没有今天的每日选股名单")
    elif not nx["rows"]:
        L.append(f"A0 名单今天没有股票 → 不买")
    elif not nx["spy_up"]:
        L.append(f"A0 名单 {len(nx['rows'])} 只（{'、'.join(tv_link(r, tg) for r in nx['rows'])}），但 SPY 在 200 天线下面 → 不买新的")
    else:
        if nx["buy"]:
            L.append("买 " + "、".join(tv_link(r, tg) for r in nx["buy"]) + f"（每只约 ${nx['slot']:,.0f}，从 {BASE} 卖出来）")
        if nx["skip"]:
            L.append("名单里 " + "、".join(f"{tv_link(r, tg)}（{w}）" for r, w in nx["skip"]) + " 不买")
    if not L:
        L.append("没有要做的")
    return L


def order_table(st):
    """🧾 订单记录：全部买卖，最新的日子在上面；可按月份看、可隐藏 QQQM 换钱。"""
    od = st.get("orders") or []
    if not od:
        return '<h3>🧾 订单记录</h3><div class="pt-card pt-mut">还没有订单。</div>'
    days = {}
    for o in od:
        days.setdefault(o["d"], []).append(o)
    months = sorted({d[:7] for d in days}, reverse=True)
    n_stk = sum(1 for o in od if o["sym"] != BASE)
    rows = ""
    for d in sorted(days, reverse=True):
        lst = days[d]
        only_base = all(o["sym"] == BASE for o in lst)
        rows += f'<tr class="pt-day" data-m="{d[:7]}" data-b="{int(only_base)}"><td colspan="8">{dlabel(d)} · {len(lst)} 笔</td></tr>'
        for o in lst:
            b = o["sym"] == BASE
            res = ""
            if "pnl" in o:
                res = f'<span class="{cls(o["pnl"])}">{o["ret"] * 100:+.1f}% · {money(o["pnl"])}</span>（{o["buy"][5:]} 买）'
            rows += (f'<tr class="{"pt-b" if b else ""}" data-m="{d[:7]}" data-b="{int(b)}"><td>{o["t"]}</td>'
                     f'<td class="{"pt-buy" if o["side"] == "买" else "pt-sell"}">{o["side"]}</td><td>{tv_link(o["sym"])}</td>'
                     f'<td>{o["sh"]:g}</td><td>{o["px"]:.2f}</td><td>${o["amt"]:,.2f}</td>'
                     f'<td style="text-align:left;white-space:normal;min-width:180px">{html.escape(o["why"])}{"<br>" + res if res else ""}</td>'
                     f'<td class="pt-mut">{o["rec"][5:]}</td></tr>')
    opts = '<option value="">全部月份</option>' + "".join(f'<option value="{m}">{m}</option>' for m in months)
    return (f'<h3>🧾 订单记录（全部 {len(od)} 笔，股票 {n_stk} 笔 · 最新的日子在上面）</h3><div class="pt-card">'
            f'<div class="pt-ctl"><label>月份 <select id="pt-om">{opts}</select></label>'
            f'<label><input type="checkbox" id="pt-ob" checked> 显示 {BASE} 换钱</label>'
            f'<a href="{CSV_URL}" target="_blank" rel="noopener">完整记录（CSV，可用 Excel 开）↗</a></div>'
            f'<div class="pt-wrap"><table class="pt-t" id="pt-ot"><tr><th>时间</th><th>买/卖</th><th>代码</th><th>股数</th><th>价格</th>'
            f'<th>金额</th><th style="text-align:left">原因 / 结果</th><th>记录于</th></tr>{rows}</table></div>'
            f'<div class="pt-mut" style="margin-top:6px">日期是美股交易日（美东）。时间：开盘 = 开盘价，盘中 = 碰到保护单的价，收盘 = 收盘价。'
            f'「记录于」= 网站第一次记下这笔的时间（GMT+8）。每笔都存进仓库，之后随时可以回头看；如果之后重算和记下的不一样，页头「数据核对」会提醒。</div></div>'
            "<script>(function(){var s=document.getElementById('pt-om'),c=document.getElementById('pt-ob');"
            "function f(){document.querySelectorAll('#pt-ot tr[data-m]').forEach(function(r){"
            "r.style.display=((s.value===''||r.dataset.m===s.value)&&(c.checked||r.dataset.b!=='1'))?'':'none';});}"
            "s.addEventListener('change',f);c.addEventListener('change',f);})();</script>")


def build_html(st):
    eq, ret = st["equity"], st["ret"]
    bq, spy = st["bench_ret"].get(BASE), st["bench_ret"].get("SPY")
    status = "✅ 模拟已结束（结算）" if st["finished"] else ("⏳ 等待开始" if not st["days"] else f"进行中 · 第 {st['days']} 个交易日")
    H = [CSS, f'<div class="pt-hero"><div class="s">💼 ${CAPITAL:,.0f} 模拟账户 · ⭐ 最终答案（A0 名单 + 闲钱放 {BASE}）· {START:%Y-%m-%d} → {END:%Y-%m-%d} · {status}</div>'
              f'<div class="big">${eq:,.2f} <span style="font-size:18px">{ret * 100:+.2f}%</span></div>'
              f'<div class="s">{vs_text(ret, bq, BASE) if bq is not None else "还没有可比较的数据"}</div></div>']
    H.append(f'<div class="pt-date"><span>📅 数据：<b>美股 {dlabel(st["asof"])} 收盘</b></span>'
             f'<span>🕒 更新：<b>{st["updated"]}</b>（GMT+8）</span>'
             f'<span>⏭ 下次更新：每个交易日早上约 06:35（GMT+8）</span></div>')
    if st["days"] and not st["finished"]:
        H.append(f'<div class="pt-next"><b>📌 下一个交易日开盘（按 {st["next"]["list_date"] or "—"} 名单和收盘）</b><br>'
                 + "<br>".join("• " + x for x in next_text(st)) + "</div>")
    win = [t for t in st["closed"] if t["pnl"] > 0]
    H.append('<div class="pt-kpis">' + "".join(f'<div class="pt-k"><span>{a}</span><b class="{c}">{b}</b></div>' for a, b, c in (
        ("账户盈亏", money(eq - CAPITAL), cls(eq - CAPITAL)),
        (f"同期全拿 {BASE}", f"{bq * 100:+.2f}%" if bq is not None else "—", cls(bq or 0)),
        ("同期全拿 SPY", f"{spy * 100:+.2f}%" if spy is not None else "—", cls(spy or 0)),
        (f"{BASE} / 持股", f"${st['base_val']:,.0f} / {len(st['open'])} 只", ""),
        ("已卖出（赚 / 亏）", f"{len(st['closed'])}（{len(win)} / {len(st['closed']) - len(win)}）", ""),
        ("SPY 200 天线", "上面（可以买）" if st["spy_up"] else "下面（不买新的）" if st["spy_up"] is False else "—", ""))) + "</div>")
    H.append(monthly(st))
    H.append(f'<h3>📈 账户走势（对比开始那天开盘全拿 {BASE} / SPY）</h3><div class="pt-card">{svg_chart(st["curve"], st["bench_curve"])}</div>')

    rows = f'<tr><td>{tv_link(BASE)} <span class="pt-mut">闲钱</span></td><td>—</td><td>{st["base_sh"]:.4f}</td><td>—</td><td>{st["base_last"]:.2f}</td><td>—</td><td>—</td><td>${st["base_val"]:,.2f}</td><td>—</td></tr>'
    rows += "".join(f'<tr><td>{tv_link(p["sym"])} <span class="pt-mut">RS {p["rs"]}</span></td><td>{dlabel(p["date"])}</td>'
                    f'<td>{p["shares"]:g}</td><td>{p["price"]:.2f}</td><td>{p["last"]:.2f}</td><td class="{cls(p["ret"])}">{p["ret"] * 100:+.1f}%</td>'
                    f'<td class="{cls(p["pnl"])}">{money(p["pnl"])}</td><td>${p["shares"] * p["last"]:,.2f}</td>'
                    f'<td>{p["stop"]:.2f} / {p["hard"]:.2f} · 第 {p["held"]}/{HOLD} 天</td></tr>' for p in st["open"])
    H.append(f'<h3>📂 现在持有（截至 {st["asof"][5:]} 收盘）</h3><div class="pt-card pt-wrap">'
             f'<table class="pt-t"><tr><th>股票</th><th>买入日（开盘）</th><th>股数</th><th>买价</th><th>最新收盘</th><th>涨跌</th><th>盈亏</th><th>市值</th><th>收盘跌破 / 保护单 · 天数</th></tr>{rows}</table></div>')

    rows = "".join(f'<tr><td>{tv_link(t["sym"])}</td><td>{dlabel(t["date"])} 开盘</td><td>{dlabel(t["exit_date"])} {"开盘" if "开盘" in t["why_exit"] else "收盘" if "收盘卖" in t["why_exit"] else "盘中"}</td><td>{t["held"]}</td>'
                   f'<td>{t["price"]:.2f} → {t["exit"]:.2f}</td><td class="{cls(t["ret"])}">{t["ret"] * 100:+.1f}%</td><td class="{cls(t["pnl"])}">{money(t["pnl"])}</td>'
                   f'<td style="text-align:left">{html.escape(t["why_exit"])}</td></tr>' for t in reversed(st["closed"]))
    H.append('<h3>✅ 已卖出</h3><div class="pt-card pt-wrap">' + (
        f'<table class="pt-t"><tr><th>股票</th><th>买入</th><th>卖出</th><th>拿了几天</th><th>买价 → 卖价</th><th>涨跌</th><th>盈亏</th><th>原因</th></tr>{rows}</table>'
        if rows else '<div class="pt-mut">还没有卖出。</div>') + "</div>")
    H.append(order_table(st))
    lg = "".join(f'<li><b>{dlabel(x["d"])}</b> {html.escape(x["what"])}</li>' for x in reversed(st["log"]))
    H.append(f'<details class="fold"><summary>📒 每天做了什么（{len(st["log"])} 条）</summary><ul class="pt-log">{lg}</ul></details>')
    H.append('<details class="fold"><summary>📜 模拟规则（照「交易系统总结」⭐ 最终答案）</summary><ul style="line-height:1.75">'
             f'<li>本金 <b>${CAPITAL:,.0f}</b>，{START:%Y-%m-%d} 开盘开始，{END:%Y-%m-%d} 收盘结算（可以延长：改 <code>模拟交易/config.json</code> 的 end）；可以买零股，不算佣金。</li>'
             f'<li><b>闲钱</b>：开始那天开盘全部买 {BASE}；没有持股的钱一直放 {BASE}。</li>'
             f'<li><b>买</b>：每日选股「A0 ⭐ 回测最佳」名单（META 就绪 + RS ≥ 90），名单那天 <b>SPY 在 200 天线上面</b>才买；下一个交易日<b>开盘</b>买，每只用账户的 <b>12.5%</b>，最多 {MAX_N} 只，钱从 {BASE} 卖出来；已持有不重买。</li>'
             f'<li><b>卖</b>：买了马上挂 −12% 保护单；收盘比买价低 8% 以上 → 下一个交易日开盘卖；否则拿满 {HOLD} 个交易日收盘卖；财报照拿。卖的钱放回 {BASE}。</li>'
             '<li>可选的「涨到 +24% 后止损提到买价」不用（回测结果一样）。</li>'
             f'<li><b>对比</b>：开始那天开盘把同一笔钱全买 {BASE}（这个系统要赢它）或 SPY 一直拿着。</li>'
             '<li>⚠ 期间短、交易少，<b>结果主要看运气，不能证明系统有效或无效</b>（回测：胜率约 38%，多赚来自少数大赢家，7 年里赢 QQQM 4 年）。SPY 在 200 天线下时整个账户就是 QQQM。</li></ul></details>')
    chk = "".join(f'<li>{"✔" if c["ok"] else "⚠"} {html.escape(c["name"])}：{html.escape(c["detail"])}</li>' for c in st["checks"])
    H.append(f'<details class="fold"><summary>🔎 数据核对</summary><ul>{chk}</ul></details>')
    H.append('<div class="pt-mut">模拟交易，不是真钱；仅供学习，不构成投资建议。</div>')
    return "".join(H)


# ---------------- 每日更新 ----------------
def update(out):
    load_cfg(out)
    P = paths(out)
    lists = a0_lists(out)
    checks = []
    bars = {}
    for s in (BASE, "SPY"):
        bars[s] = daily_bars(s, "2y")
    days = [d for d in sorted(bars[BASE]) if START <= d <= END]
    # 日线缺一天的检查（2026-12-23 少了 12-22：曲线跳过一天、「第几个交易日」少 1、当天开盘用了前一天的名单）
    from common import missing_sessions
    gap = [d for d in missing_sessions(sorted(bars[BASE]), lookback=(END - START).days + 30) if START <= d]
    checks.append(dict(name="交易日有没有缺", ok=not gap, critical=False,
                       detail=(f"Yahoo 的 {BASE} 日线缺 {'、'.join(str(d) for d in gap)}，那天的买卖没有算进去；下次更新 Yahoo 补上后会自动重算" if gap
                               else f"{START} 起 {len(days)} 个交易日都齐全")))
    want = sorted({r[0] for d, v in lists.items() if d >= START - dt.timedelta(days=7) for r in v["rows"]})
    for s in want:
        try:
            bars[s] = daily_bars(s)
        except Exception as e:
            checks.append(dict(name=f"{s} 日线", ok=False, detail=f"Yahoo 取不到（{type(e).__name__}）", critical=False))
    try:
        rows = tv_scan({"filter": [{"left": "name", "operation": "in_range", "right": [BASE, "SPY"] + want}],
                        "columns": ["name", "close"], "range": [0, 200]})
        tv = {}
        for r in rows:
            ex, sym = r["s"].split(":", 1)
            if sym not in EXCH:
                EXCH[sym], tv[sym] = ex, r["d"][1]
    except Exception as e:
        tv = {}
        checks.append(dict(name="TradingView", ok=False, detail=f"取不到（{type(e).__name__}）", critical=False))
    r = simulate(days, lists, bars) if days else dict(curve=[], closed=[], open=[], base_sh=0, log=[], sell_next=[], orders=[])
    base_last = bars[BASE][days[-1]]["c"] if days else 0
    bench_curve, bench_ret = {}, {}
    for k in (BASE, "SPY"):
        if days and all(d in bars[k] for d in days):
            sh = CAPITAL / bars[k][days[0]]["o"]
            bench_curve[k] = {str(d): sh * bars[k][d]["c"] for d in days}
            bench_ret[k] = bench_curve[k][str(days[-1])] / CAPITAL - 1
    equity = r["curve"][-1]["eq"] if r["curve"] else CAPITAL
    for p in r["open"]:
        p["last"] = p.get("last", p["price"])
        p["ret"] = p["last"] / p["price"] - 1
        p["pnl"] = round(p["shares"] * (p["last"] - p["price"]), 2)
        p["stop"], p["hard"] = p["price"] * (1 - STOP), p["price"] * (1 - HARD)

    # 下一个交易日开盘：最新名单（日期 = 最后一个交易日）
    asof = days[-1] if days else None
    lst = lists.get(asof) if asof else None
    held = {p["sym"] for p in r["open"]} - set(r["sell_next"])
    nxt = dict(list_date=str(asof) if lst else None, rows=[x[0] for x in (lst or {}).get("rows", [])],
               spy_up=(lst or {}).get("spy_up"), sell=r["sell_next"], buy=[], skip=[], slot=equity * SLOT)
    if lst and lst["spy_up"]:
        n = len(held)
        for sym, rs, _ in sorted(lst["rows"], key=lambda x: -x[1]):
            if sym in held:
                nxt["skip"].append((sym, "已经持有"))
            elif n >= MAX_N:
                nxt["skip"].append((sym, f"已经有 {MAX_N} 只"))
            else:
                nxt["buy"].append(sym)
                n += 1

    # 核对 ①：名单收盘价（md）vs Yahoo 同一天收盘 → 确认名单日期和价格对得上
    bad = []
    n_ok = 0
    for d, v in lists.items():
        if d < START - dt.timedelta(days=7):
            continue
        for sym, rs, c in v["rows"]:
            b = bars.get(sym, {}).get(d)
            if b:
                if abs(b["c"] / c - 1) <= 0.003:
                    n_ok += 1
                else:
                    bad.append(f"{sym} {d:%m-%d} 名单 {c} vs Yahoo {b['c']:.2f}")
    checks.append(dict(name="名单收盘价", ok=not bad, critical=False,
                       detail=f"{n_ok} 笔名单收盘价和 Yahoo 同一天收盘一致（≤0.3%，确认名单日期对）" + (f"；不一致：{'; '.join(bad[:5])}" if bad else "")))
    # 核对 ②：名单写的「SPY 在不在 200 天线上」vs 自己用 Yahoo 算
    spy = bars["SPY"]
    sd = sorted(spy)
    mism, n_ok = [], 0
    for d, v in lists.items():
        if d < START - dt.timedelta(days=7) or d not in spy or v["spy_up"] is None:
            continue
        k = sd.index(d)
        if k < 199:
            continue
        ma = sum(spy[x]["c"] for x in sd[k - 199:k + 1]) / 200
        mine = spy[d]["c"] > ma
        if mine == v["spy_up"]:
            n_ok += 1
        else:
            mism.append(f"{d:%m-%d} 名单写{'上面' if v['spy_up'] else '下面'}，Yahoo 算 SPY {spy[d]['c']:.2f} vs 200 天线 {ma:.2f}")
    checks.append(dict(name="SPY 200 天线", ok=not mism, critical=False,
                       detail=f"{n_ok} 天名单写的和 Yahoo 自己算的一致" + (f"；不一致：{'; '.join(mism)}" if mism else "")))
    # 核对 ③：QQQM / SPY / 持股最新收盘 Yahoo vs TradingView
    for s, last in [(BASE, base_last), ("SPY", spy[days[-1]]["c"] if days else 0)] + [(p["sym"], p["last"]) for p in r["open"]]:
        t = tv.get(s)
        if not last:
            continue
        ok = bool(t) and abs(t / last - 1) <= 0.01
        checks.append(dict(name=f"{s} 收盘", ok=ok, critical=False,
                           detail=f"Yahoo {last:.2f} vs TradingView {t:.2f}" if t else "TradingView 取不到"))

    # 订单记录：存进仓库（orders.json + orders.csv），每笔记下「第一次记录」的时间；和之前记下的不一样就在核对提醒
    now8 = dt.datetime.now(GMT8)
    upd = now8.strftime("%Y-%m-%d %H:%M")
    prev = {okey(o): o for o in load(P["orders"], [])}
    orders, changed = [], []
    for o in r["orders"]:
        old = prev.pop(okey(o), None)
        o["rec"] = (old or {}).get("rec", upd)
        if old and (abs(old["px"] / o["px"] - 1) > 0.005 or abs(old["sh"] - o["sh"]) > 0.001 * max(1, o["sh"])):
            changed.append(f"{o['d'][5:]} {o['side']} {o['sym']} 原本 {old['sh']:g} 股 × {old['px']:.2f}，现在 {o['sh']:g} × {o['px']:.2f}")
        orders.append(o)
    gone = [f"{o['d'][5:]} {o['side']} {o['sym']}" for o in prev.values()]
    save(P["orders"], orders)
    with open(P["csv"], "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["日期(美东)", "时间", "买/卖", "代码", "股数", "价格", "金额", "原因", "盈亏", "涨跌%", "第一次记录(GMT+8)"])
        for o in orders:
            w.writerow([o["d"], o["t"], o["side"], o["sym"], f"{o['sh']:g}", f"{o['px']:.2f}", f"{o['amt']:.2f}", o["why"],
                        f"{o['pnl']:.2f}" if "pnl" in o else "", f"{o['ret'] * 100:.2f}" if "ret" in o else "", o["rec"]])
    checks.append(dict(name="订单记录", ok=not changed and not gone, critical=False,
                       detail=f"{len(orders)} 笔，和之前记下的一致" if not changed and not gone else
                       f"{len(orders)} 笔；和之前记下的不同（多半是 Yahoo 修正了价格或名单补跑）：" + "；".join((changed + [x + " 不见了" for x in gone])[:5])))

    st = dict(asof=str(asof or START), updated=upd, orders=orders, days=len(days), finished=bool(days) and days[-1] >= END, equity=round(equity, 2),
              ret=equity / CAPITAL - 1, bench_ret=bench_ret, bench_curve=bench_curve, curve=r["curve"], closed=r["closed"],
              open=r["open"], base_sh=r["base_sh"], base_last=base_last, base_val=round(r["base_sh"] * base_last, 2),
              spy_up=(lst or {}).get("spy_up"), next=nxt, log=r["log"], exch=EXCH, checks=checks)
    save(P["state"], st)
    with open(P["html"], "w", encoding="utf-8") as f:
        f.write(build_html(st))
    sub = f"{st['ret'] * 100:+.1f}%" + (f" · {BASE} {bench_ret[BASE] * 100:+.1f}%" if BASE in bench_ret else "")
    return dict(html=P["html"], sub=sub, date=st["asof"], checks=checks)


def telegram_lines(out):
    """早报里的「模拟账户」一段（morning_brief.py 调用）。没有结果回传 []。"""
    load_cfg(out)
    st = load(paths(out)["state"], None)
    if not st or not st.get("days") or "next" not in st:
        return []
    EXCH.update(st.get("exch", {}))
    eq, ret, bq, spy = st["equity"], st["ret"], st["bench_ret"].get(BASE), st["bench_ret"].get("SPY")
    dot = "🟢" if ret > 0 else "🔴" if ret < 0 else "⚪"
    L = [f"{dot} 净值 <b>${eq:,.2f}</b>（<b>{ret * 100:+.2f}%</b>）"
         + (f" · 全拿 {BASE} {bq * 100:+.2f}%" if bq is not None else "") + (f" · SPY {spy * 100:+.2f}%" if spy is not None else "")]
    if bq is not None:
        L.append("↳ " + vs_text(ret, bq, BASE))
    L.append(f"• {tv_link(BASE, True)} ${st['base_val']:,.0f}（闲钱）")
    for p in st["open"]:
        L.append(f"• 持有 {tv_link(p['sym'], True)} {p['ret'] * 100:+.1f}%（{money(p['pnl'])}）· 第 {p['held']}/{HOLD} 天 · 收盘跌破 {p['stop']:.2f} 就卖")
    for t in st["closed"]:
        if t["exit_date"] == st["asof"]:
            L.append(f"• 卖出 {tv_link(t['sym'], True)} {t['ret'] * 100:+.1f}%（{money(t['pnl'])}）· {t['why_exit']}")
    for x in st["log"]:
        if x["d"] == st["asof"] and x["what"].startswith("买 "):
            L.append(f"• {st['asof'][5:]} 开盘{x['what'].split('，卖')[0]}")
    if not st["finished"]:
        L.append("📌 今晚开盘：" + "；".join(next_text(st, True)))
    tag = "已结算" if st["finished"] else f"第 {st['days']} 个交易日"
    return [f"💼 ${CAPITAL:,.0f} 模拟账户 · ⭐ 最终答案（{START:%m-%d} 起 · {tag} · 截至 {st['asof'][5:]} 收盘）", *L]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    print(json.dumps(update(a[0] if a else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), ensure_ascii=False, default=str))
