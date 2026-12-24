"""J Law 大盘体温计 —— 每日判断「躺赚 / 警戒 / 血汗钱」并生成中文报告。

规则来自 TTT 课程与 J Law 公开视频（4 大见顶信号、8 大见底信号、检查清单 A 部分）。
数据：SPY / QQQ 日线（Yahoo Finance），市场宽度用 TradingView 选股器统计
美股市值 ≥ 100 亿美元的股票（约 1,000 只，作为标普 500 宽度的近似）。

用法：python market_regime.py [输出目录]
输出：<输出目录>/大盘报告/YYYY-MM-DD.md，并追加 <输出目录>/大盘报告/大盘历史.csv
仅供学习，不构成投资建议。
"""
import csv
import datetime as dt
import json
import os
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import missing_sessions      # noqa: E402

OUT_DIR = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORT_DIR = os.path.join(OUT_DIR, "大盘报告")
HIST = os.path.join(REPORT_DIR, "大盘历史.csv")
SECTOR_HIST = os.path.join(REPORT_DIR, "行业历史.csv")
SCAN = "https://scanner.tradingview.com/america/scan"
# 11 个 SPDR 行业 ETF（标普 500 行业指数）：代码、中文名、进攻/防守
SECTORS = [("XLK", "科技", "进攻"), ("XLY", "可选消费", "进攻"), ("XLC", "通讯服务", "进攻"), ("XLF", "金融", "进攻"),
           ("XLI", "工业", "进攻"), ("XLB", "原材料", "进攻"), ("XLE", "能源", "其他"), ("XLV", "医疗保健", "防守"),
           ("XLP", "必需消费", "防守"), ("XLU", "公用事业", "防守"), ("XLRE", "房地产", "防守")]
EXCH = {"SPY": "AMEX", "QQQ": "NASDAQ", **{x[0]: "AMEX" for x in SECTORS}}
TV = "https://www.tradingview.com/chart/?symbol="


def tv_url(sym, ex=None):
    ex = ex or EXCH.get(sym)
    return TV + urllib.parse.quote(f"{ex}:{sym}" if ex else sym, safe="")


def tv_link(sym, ex=None, label=None):
    return (f'<a href="{tv_url(sym, ex)}" target="_blank" rel="noopener" title="在 TradingView 打开 {sym} 的图表" '
            f'style="color:#1565C0;text-decoration:none;font-weight:700;">{label or sym} <span style="font-size:11px;">📈</span></a>')


def tv_rs_link(sym):
    """相对强弱图：行业 ETF ÷ SPY（线向上 = 跑赢大盘）。"""
    url = TV + urllib.parse.quote(f"{EXCH[sym]}:{sym}/AMEX:SPY", safe="")
    return (f'<a href="{url}" target="_blank" rel="noopener" title="在 TradingView 打开 {sym}/SPY 相对强弱图" '
            f'style="color:#1565C0;text-decoration:none;font-size:12px;">RS 图</a>')


def http_json(url, body=None):
    data = json.dumps(body).encode() if body else None
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=60))


def daily(sym):
    """Yahoo 2 年日线。最近 15 天缺了某个交易日就再取（最多 3 次）；还是缺，main() 的数据核对会列为严重问题。"""
    rows = []
    for k in range(3):
        d = http_json(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=2y&interval=1d")["chart"]["result"][0]
        q = d["indicators"]["quote"][0]
        rows = [dict(date=dt.date.fromtimestamp(t), o=o, h=h, l=l, c=c, v=v)
                for t, o, h, l, c, v in zip(d["timestamp"], q["open"], q["high"], q["low"], q["close"], q["volume"])
                if None not in (o, h, l, c, v)]
        if not missing_sessions([r["date"] for r in rows]):
            break
        time.sleep(20 * (k + 1))
    return rows


def sma(vals, n, back=0):
    end = len(vals) - back
    return sum(vals[end - n:end]) / n if end >= n else None


def quad_witching(d):
    return d.month in (3, 6, 9, 12) and d.weekday() == 4 and 15 <= d.day <= 21


def analyse(sym):
    rows = daily(sym)
    c = [r["c"] for r in rows]
    last = rows[-1]
    m = {k: sma(c, k) for k in (10, 20, 50, 200)}
    m50_5 = sma(c, 50, 5)
    m200_20 = sma(c, 200, 20)
    # 出货日：下跌 ≥0.2%，成交量高于前一日；排除四巫日（最近 20 个交易日）
    dist = []
    for i in range(len(rows) - 20, len(rows)):
        r, p = rows[i], rows[i - 1]
        if r["c"] < p["c"] * 0.998 and r["v"] > p["v"] and not quad_witching(r["date"]):
            dist.append(r["date"])
    # 突兀走势：最近 10 日单日跌 ≥3%，或跳空低开且收在当日低位 1/4
    abnormal = []
    for i in range(len(rows) - 10, len(rows)):
        r, p = rows[i], rows[i - 1]
        chg = r["c"] / p["c"] - 1
        gap = r["o"] < p["l"] and (r["c"] - r["l"]) <= 0.25 * (r["h"] - r["l"])
        if chg <= -0.03 or gap:
            abnormal.append((r["date"], round(chg * 100, 1)))
    # 急涨后最大跌幅：最近 5 日内出现 63 日最大单日跌幅
    chgs = [rows[i]["c"] / rows[i - 1]["c"] - 1 for i in range(len(rows) - 63, len(rows))]
    worst_recent = min(chgs[-5:]) == min(chgs) and min(chgs) < -0.015
    # 见底信号相关
    low63 = min(r["l"] for r in rows[-63:])
    rebound = c[-1] / low63 - 1
    return dict(sym=sym, date=last["date"], close=c[-1], rows=rows, chg1d=c[-1] / c[-2] - 1, perf1m=c[-1] / c[-22] - 1,
                sma=m, sma50_up=m[50] > m50_5, sma200_up=m[200] > m200_20,
                dist=dist, abnormal=abnormal, worst_recent=worst_recent, rebound=rebound,
                high20=c[-1] >= max(c[-20:]), cross=m[50] > m[200])


def breadth():
    body = {"filter": [{"left": "type", "operation": "equal", "right": "stock"},
                       {"left": "market_cap_basic", "operation": "egreater", "right": 1e10},
                       {"left": "exchange", "operation": "in_range", "right": ["NYSE", "NASDAQ", "AMEX"]}],
            "columns": ["close", "SMA50", "SMA200"], "range": [0, 3000]}
    d = [x["d"] for x in http_json(SCAN, body)["data"]]
    n = len(d)
    a50 = sum(1 for x in d if x[1] and x[0] > x[1]) / n * 100
    a200 = sum(1 for x in d if x[2] and x[0] > x[2]) / n * 100
    return n, a50, a200


def stage2_count():
    """JLaw Stage 2 筛选器（与 TradingView 中设置的一致，表现门槛用固定 5% / 14%）。"""
    body = {"filter": [{"left": "type", "operation": "equal", "right": "stock"},
                       {"left": "exchange", "operation": "in_range", "right": ["NYSE", "NASDAQ", "AMEX"]},
                       {"left": "market_cap_basic", "operation": "egreater", "right": 3e9},
                       {"left": "close", "operation": "egreater", "right": 10},
                       {"left": "volume", "operation": "egreater", "right": 5e5},
                       {"left": "average_volume_90d_calc", "operation": "egreater", "right": 5e5},
                       {"left": "Value.Traded", "operation": "egreater", "right": 5e7},
                       {"left": "SMA10", "operation": "egreater", "right": "SMA20"},
                       {"left": "close", "operation": "egreater", "right": "SMA200"},
                       {"left": "Perf.1M", "operation": "egreater", "right": 5},
                       {"left": "Perf.6M", "operation": "egreater", "right": 14}],
            "columns": ["name", "close", "price_52_week_high", "Perf.6M", "sector", "exchange"],
            "sort": {"sortBy": "Perf.6M", "sortOrder": "desc"}, "range": [0, 1000]}
    d = http_json(SCAN, body)["data"]
    near = [x["d"] for x in d if x["d"][2] and x["d"][1] >= 0.95 * x["d"][2]]
    return len(d), near[:15]


FNG_ZH = {"extreme fear": "极度恐惧", "fear": "恐惧", "neutral": "中性", "greed": "贪婪", "extreme greed": "极度贪婪"}
FNG_PARTS = [("market_momentum_sp500", "市场动能（标普 vs 125 天线）"), ("stock_price_strength", "股价强度（新高 vs 新低）"),
             ("stock_price_breadth", "股价宽度（成交量）"), ("put_call_options", "看跌 / 看涨期权"),
             ("market_volatility_vix", "市场波动（VIX）"), ("safe_haven_demand", "避险需求（股 vs 债）"),
             ("junk_bond_demand", "垃圾债需求")]


def fear_greed():
    """CNN 恐惧与贪婪指数（0–100）。这是 CNN 网页用的接口，不是公开 API，取不到时返回 None。"""
    req = urllib.request.Request("https://production.dataviz.cnn.io/index/fearandgreed/graphdata", headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36",
        "Referer": "https://www.cnn.com/markets/fear-and-greed", "Accept": "application/json"})
    try:
        d = json.load(urllib.request.urlopen(req, timeout=30))
        f = d["fear_and_greed"]
        return dict(score=f["score"], rating=f["rating"], time=dt.datetime.fromisoformat(f["timestamp"]),
                    prev=f.get("previous_close"), wk=f.get("previous_1_week"), mo=f.get("previous_1_month"), yr=f.get("previous_1_year"),
                    hist=[x["y"] for x in d["fear_and_greed_historical"]["data"]],
                    vix=d["market_volatility_vix"]["data"][-1]["y"],
                    parts=[(zh, d[k]["score"], d[k]["rating"]) for k, zh in FNG_PARTS if k in d])
    except Exception as e:
        print("CNN 恐惧贪婪指数取不到：", type(e).__name__, file=sys.stderr)
        return None


def vix_stats():
    rows = daily("%5EVIX")
    c = [r["c"] for r in rows]
    yr = c[-252:]
    return dict(close=c[-1], date=rows[-1]["date"], d1=c[-1] - c[-2], w1=c[-1] - c[-6], sma20=sma(c, 20), hi=max(yr), lo=min(yr),
                pctile=sum(1 for x in yr if x <= c[-1]) / len(yr) * 100, hist=yr)


def fear_html(fng, vix):
    """恐惧指数区块：CNN 恐惧贪婪（越低越恐惧）+ VIX（越高越恐惧）。"""
    td = 'style="padding:4px 6px;border-bottom:1px solid #eee;"'
    colour = lambda v: "#C62828" if v < 25 else "#E65100" if v < 45 else "#555" if v <= 55 else "#689F38" if v <= 75 else "#2E7D32"
    box = 'style="flex:1 1 300px;border:1px solid #e3e3e3;border-radius:6px;padding:10px 12px;"'
    if fng:
        s = fng["score"]
        col = colour(s)
        bands = "".join(f'<div style="flex:0 0 {w}%;background:{c};color:#fff;font-size:10px;text-align:center;line-height:14px;">{t}</div>'
                        for w, c, t in ((25, "#C62828", "极度恐惧"), (20, "#E65100", "恐惧"), (10, "#888", "中性"), (20, "#689F38", "贪婪"), (25, "#2E7D32", "极度贪婪")))
        cmp_ = "".join(f'<span style="margin-right:12px;white-space:nowrap;">{t} <b style="color:{colour(v)};">{v:.0f}</b></span>'
                       for t, v in (("昨日", fng["prev"]), ("1 周前", fng["wk"]), ("1 个月前", fng["mo"]), ("1 年前", fng["yr"])) if v is not None)
        parts = "".join(f'<tr><td {td}>{zh}</td><td {td}><b style="color:{colour(sc)};">{sc:.0f}</b></td>'
                        f'<td {td}>{FNG_ZH.get(rt, rt)}</td></tr>' for zh, sc, rt in fng["parts"])
        left = f"""<div {box}><div style="font-size:12px;color:#666;">CNN 恐惧与贪婪指数（0 = 极度恐惧，100 = 极度贪婪）</div>
<div style="font-size:30px;font-weight:700;color:{col};line-height:1.3;">{s:.0f} <span style="font-size:17px;">{FNG_ZH.get(fng["rating"], fng["rating"])}</span></div>
<div style="position:relative;margin:4px 0 10px;"><div style="display:flex;border-radius:3px;overflow:hidden;">{bands}</div>
<div style="position:absolute;left:{s:.1f}%;top:-3px;width:3px;height:20px;background:#111;margin-left:-1px;"></div></div>
<div style="font-size:12px;line-height:1.7;">{cmp_}</div>
<div style="font-size:12px;color:#666;margin-top:4px;">近 1 年走势 {sparkline(fng["hist"], 200, 28, "#666")}</div>
<details style="margin-top:6px;font-size:12px;"><summary style="cursor:pointer;color:#1565C0;">7 个分项</summary>
<table style="width:100%;border-collapse:collapse;margin-top:4px;">{parts}</table></details></div>"""
    else:
        left = (f'<div {box}><div style="font-size:12px;color:#666;">CNN 恐惧与贪婪指数</div><div style="margin-top:8px;color:#B26A00;font-size:13px;">'
                '今天取不到 CNN 的数据，请看右边的 VIX，或到 CNN 网站查看。</div></div>')
    if vix:
        v = vix["close"]
        lab, col = (("平静", "#2E7D32") if v < 15 else ("正常", "#555") if v < 20 else ("偏高", "#E65100") if v < 30 else ("恐慌", "#C62828"))
        rc = lambda x: "#C62828" if x > 0 else "#2E7D32" if x < 0 else "#555"     # VIX 上升 = 恐惧增加，用红色
        right = f"""<div {box}><div style="font-size:12px;color:#666;">VIX 恐慌指数（越高越恐慌）</div>
<div style="font-size:30px;font-weight:700;color:{col};line-height:1.3;">{tv_link("VIX", "TVC", f"{v:.2f}")} <span style="font-size:17px;">{lab}</span></div>
<div style="font-size:12px;line-height:1.7;margin-top:6px;">当日 <b style="color:{rc(vix["d1"])};">{vix["d1"]:+.2f}</b> · 1 周 <b style="color:{rc(vix["w1"])};">{vix["w1"]:+.2f}</b> · 20 天线 {vix["sma20"]:.2f}<br>
近 1 年范围 {vix["lo"]:.1f}–{vix["hi"]:.1f}，比过去 1 年 <b>{vix["pctile"]:.0f}%</b> 的日子高</div>
<div style="font-size:12px;color:#666;margin-top:4px;">近 1 年走势 {sparkline(vix["hist"], 200, 28, "#666")}</div></div>"""
    else:
        right = f'<div {box}><div style="font-size:12px;color:#666;">VIX 恐慌指数</div><div style="margin-top:8px;color:#B26A00;font-size:13px;">今天取不到 VIX。</div></div>'
    note = ""
    if fng and vix:
        ok = abs(fng["vix"] / vix["close"] - 1) <= 0.03
        note = (f'<span style="color:{"#2E7D32" if ok else "#C62828"};">数据核对：VIX {vix["close"]:.2f}（Yahoo）/ {fng["vix"]:.2f}（CNN）'
                f'{"一致" if ok else "不一致，请以官方为准"}。</span>')
    stamp = f'CNN 数据时间 {fng["time"]:%m-%d %H:%M} UTC。' if fng else ""
    return f"""<h3 style="margin:18px 0 6px;">恐惧指数</h3><div style="display:flex;flex-wrap:wrap;gap:12px;">{left}{right}</div>
<p style="margin:6px 0 0;font-size:11px;color:#777;line-height:1.5;">恐惧指数只反映市场情绪，不是买卖信号：极度恐惧常在急跌时出现，但大盘可以继续下跌，仍要以上面的大盘状态和见底信号为准。{stamp}</p>"""


# ---------------- 信用市场：科技 / AI 公司债券 ----------------
CREDIT_HIST = os.path.join(REPORT_DIR, "信用历史.csv")
# (代码, 中文名, TradingView 债券名称关键字, 目标到期年份范围)
ISSUERS = [("MSFT", "微软", "Microsoft Corporation", (2034, 2037)), ("AAPL", "苹果", "Apple Inc.", (2034, 2037)),
           ("GOOGL", "Alphabet", "Alphabet Inc.", (2034, 2037)), ("AMZN", "亚马逊", "Amazon.com, Inc.", (2034, 2037)),
           ("META", "Meta", "Meta Platforms, Inc.", (2034, 2037)), ("NVDA", "英伟达", "NVIDIA Corporation", (2034, 2037)),
           ("ORCL", "甲骨文", "Oracle Corporation", (2034, 2037)), ("CRWV", "CoreWeave", "CoreWeave, Inc.", (2030, 2033))]
UST = [("US02Y", 2), ("US05Y", 5), ("US10Y", 10), ("US30Y", 30)]
FRED = [("BAMLC0A0CM", "投资级公司债利差"), ("BAMLH0A0HYM2", "高收益（垃圾）债利差")]


def tv_post(market, body):
    req = urllib.request.Request(f"https://scanner.tradingview.com/{market}/scan", data=json.dumps(body).encode(),
                                 headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=60))["data"]


def ust_curve():
    d = tv_post("global", {"symbols": {"tickers": [f"TVC:{x}" for x, _ in UST]}, "columns": ["name", "close"]})
    got = {r["d"][0]: r["d"][1] for r in d}
    return [(yrs, got[k]) for k, yrs in UST if got.get(k)]


def ust_at(curve, yrs):
    """美债收益率曲线按年期线性插值。"""
    if yrs <= curve[0][0]:
        return curve[0][1]
    for (a, ya), (b, yb) in zip(curve, curve[1:]):
        if a <= yrs <= b:
            return ya + (yb - ya) * (yrs - a) / (b - a)
    return curve[-1][1]


def pick_bond(name, window, today, prefer=None):
    """同一只债券在多个交易所报价：按名称合并取中位数；优先有美国 FINRA 报价、到期在目标范围内、离 10 年最近的。"""
    rows = tv_post("bond", {"filter": [{"left": "description", "operation": "match", "right": name.split(",")[0]},
                                       {"left": "maturity_date", "operation": "in_range",
                                        "right": [window[0] * 10000 + 101, window[1] * 10000 + 1231]}],
                            "columns": ["description", "yield_to_maturity", "maturity_date", "close"], "range": [0, 300]})
    bonds = {}
    for r in rows:
        desc, y, mat, px = r["d"]
        if not desc.startswith(name) or not y or y <= 0 or not px or "Conv" in desc:
            continue
        b = bonds.setdefault(desc, dict(desc=desc, mat=mat, ys=[], px=[], finra=None))
        b["ys"].append(y)
        b["px"].append(px)
        if r["s"].startswith("FINRA:"):
            b["finra"] = (y, px)
    if not bonds:
        return None
    target = today.year + 10

    def key(b):
        return (b["finra"] is None, abs(b["mat"] // 10000 - target), -len(b["ys"]))
    # 上次用的那只还有报价就继续用，利差一周变化才是同一只债券比较
    b = bonds[prefer] if prefer in bonds else sorted(bonds.values(), key=lambda b: (key(b), b["desc"]))[0]
    med = lambda xs: sorted(xs)[len(xs) // 2]
    y, px = b["finra"] if b["finra"] else (med(b["ys"]), med(b["px"]))
    mat = dt.date(b["mat"] // 10000, b["mat"] // 100 % 100, b["mat"] % 100)
    return dict(desc=b["desc"], mat=mat, y=y, px=px, venues=len(b["ys"]), finra=bool(b["finra"]),
                spread_q=(max(b["ys"]) - min(b["ys"])) * 100)


def fred_last(sid):
    """FRED（圣路易斯联储）的 ICE BofA 利差，最近值和约一个月前的值。取不到返回 None。"""
    try:
        req = urllib.request.Request(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}", headers={"User-Agent": "Mozilla/5.0"})
        lines = urllib.request.urlopen(req, timeout=40).read().decode().strip().splitlines()[1:]
        vals = [(a, float(b)) for a, b in (x.split(",") for x in lines) if b not in (".", "")]
        return dict(date=vals[-1][0], v=vals[-1][1], m1=vals[-22][1], y1=vals[-253][1] if len(vals) > 253 else None,
                    lo=min(v for _, v in vals[-1260:]), hi=max(v for _, v in vals[-1260:]))
    except Exception as e:
        print("FRED 取不到：", sid, type(e).__name__, file=sys.stderr)
        return None


def etf_credit():
    """备用：高收益债 ETF（HYG）相对国债 ETF（IEF）近 1 个月的表现，跑输 = 市场开始担心违约。"""
    out = {}
    for sym in ("HYG", "LQD", "IEF"):
        c = [r["c"] for r in daily(sym)]
        out[sym] = dict(close=c[-1], m1=(c[-1] / c[-22] - 1) * 100, above50=c[-1] > sma(c, 50))
    return out


def load_credit_hist():
    if not os.path.exists(CREDIT_HIST):
        return []
    with open(CREDIT_HIST, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


# 2026-11-12 起债券选股器失效，改按代码直接取报价（tools/tv_quote.py）。每家固定同一只债券（和 信用历史.csv 一样），
# 第一个是 FINRA（美国成交价，延迟约 4 小时），第二个是德国交易所报价（核对用）；CoreWeave 这只是 RegS，只在德国交易。
# 换债券时两个代码都要改，代码可用 symbol-search.tradingview.com/symbol_search/v3/?text=<债券名>&search_type=bond 查。
BOND_TICKERS = {
    "MSFT": ("Microsoft Corporation 3.45% 08-AUG-2036", "FINRA:MSFT4389879", "FWB:US594918BS2"),
    "AAPL": ("Apple Inc. 4.5% 23-FEB-2036", "FINRA:AAPL4336436", "FWB:US37833BW9"),
    "GOOGL": ("Alphabet Inc. 4.8% 15-FEB-2036", "FINRA:GOOG6308907", "FWB:US2079KBM8"),
    "AMZN": ("Amazon.com, Inc. 4.875% 13-MAR-2036", "FINRA:AMZN6336477", "FWB:US23135DF0"),
    "META": ("Meta Platforms, Inc. 5.25% 15-MAY-2036", "FINRA:FB6383866", "FWB:US30303MAH5"),
    "NVDA": ("NVIDIA Corporation 4.95% 15-JUN-2036", "FINRA:NVDA6427659", "FWB:US67066GAT1"),
    "ORCL": ("Oracle Corporation 5.7% 04-FEB-2036", "FINRA:ORCL6302370", "FWB:US68389XDZ5"),
    "CRWV": ("CoreWeave, Inc. 8.5% 15-JUL-2032 RegS", "FWB:XS333313928", "GETTEX:A4EWUD"),
}


def ws_bonds(today):
    """按代码取报价（主来源 + 第二来源），自己算到期收益率。回传 {sym: dict(desc, mat, y, px, …)}。"""
    import tv_quote
    q = tv_quote.quotes([t for _, a, b in BOND_TICKERS.values() for t in (a, b)])
    out = {}
    for sym, (desc, main_t, alt_t) in BOND_TICKERS.items():
        cm = tv_quote.parse_bond(desc)
        m, a = q.get(main_t) or {}, q.get(alt_t) or {}
        if not cm or not m.get("lp") or not m.get("lp_time"):
            continue
        cpn, mat = cm
        qd = dt.datetime.fromtimestamp(m["lp_time"], dt.timezone.utc).date()
        if (today - qd).days > 5:                              # 报价太旧不用
            continue
        y = tv_quote.ytm(m["lp"], cpn, mat, qd)
        alt = a.get("lp") if a.get("lp_time") and (today - dt.datetime.fromtimestamp(a["lp_time"], dt.timezone.utc).date()).days <= 5 else None
        out[sym] = dict(desc=desc, mat=mat, y=y, px=m["lp"], venues=2 if alt else 1, finra=main_t.startswith("FINRA:"),
                        spread_q=abs(tv_quote.ytm(alt, cpn, mat, qd) - y) * 100 if alt else 0.0, qdate=str(qd),
                        px2=alt, src=main_t, src2=alt_t, tv_y=m.get("yield_to_maturity"))
    return out


def credit(today, hist=()):
    last_bond = {h["sym"]: h["bond"] for h in hist}            # 历史按日期排，后面的覆盖前面的
    curve = ust_curve()
    rows = []
    for sym, zh, name, window in ISSUERS:
        try:
            b = pick_bond(name, window, today, last_bond.get(sym))
        except Exception:
            b = None
        rows.append(b)
    if not any(rows):
        try:
            got = ws_bonds(today)
        except Exception as e:
            print("债券报价（websocket）取不到：", type(e).__name__, file=sys.stderr)
            got = {}
        rows = [got.get(sym) for sym, *_ in ISSUERS]
    rows, raw = [], rows
    for (sym, zh, name, window), b in zip(ISSUERS, raw):
        if b:
            yrs = (b["mat"] - today).days / 365.25
            b.update(sym=sym, zh=zh, yrs=yrs, ust=ust_at(curve, yrs), spread=(b["y"] - ust_at(curve, yrs)) * 100,
                     short=b["desc"][len(name):].strip())
        rows.append(b or dict(sym=sym, zh=zh))
    stale = None
    if not any(r.get("y") for r in rows) and hist:
        # TradingView 债券选股器整个取不到时（2026-11-12 起它不理会筛选条件），沿用最近一天的记录，页面写明是哪一天的
        stale = max(h["date"] for h in hist)
        last = {h["sym"]: h for h in hist if h["date"] == stale}
        rows = []
        for sym, zh, name, window in ISSUERS:
            h = last.get(sym)
            if h:
                rows.append(dict(sym=sym, zh=zh, desc=h["bond"], short=h["bond"][len(name):].strip(), y=float(h["yield"]),
                                 spread=float(h["spread_bp"]), ust=float(h["yield"]) - float(h["spread_bp"]) / 100, px=None,
                                 venues=0, finra=False))
            else:
                rows.append(dict(sym=sym, zh=zh))
    fred = {sid: fred_last(sid) for sid, _ in FRED}
    try:
        etf = etf_credit()
    except Exception:
        etf = None
    return dict(curve=curve, rows=rows, fred=fred, etf=etf, stale=stale)


def save_credit_hist(today, cr, hist):
    if cr.get("stale") or any(h["date"] == str(today) for h in hist):      # 沿用旧数据的那天不写进历史
        return
    new = not os.path.exists(CREDIT_HIST)
    with open(CREDIT_HIST, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["date", "sym", "bond", "yield", "spread_bp"])
        for r in cr["rows"]:
            if r.get("y"):
                w.writerow([today, r["sym"], r["desc"], round(r["y"], 3), round(r["spread"])])


def bond_tol(r):
    """两个交易所收益率可以差多少基点：一般 30；高收益债交易少，用收益率的 5%（例如 15% → 75 基点）。"""
    return max(30, r["y"] * 5)


def bond_ok(rows):
    got = [r for r in rows if r.get("y")]
    return len(got) == len(rows) and not any(r.get("venues", 0) >= 2 and r["spread_q"] > bond_tol(r) for r in got)         and not any(r.get("tv_y") and abs(r["y"] - r["tv_y"]) > 0.15 for r in got)


def bond_check_txt(rows):
    """债券报价核对：主来源 vs 第二来源的收益率差（≤30 基点）；自己算的到期收益率 vs TradingView 给的（≤0.15 个百分点）。"""
    got = [r for r in rows if r.get("y")]
    bad = [f'{r["sym"]} 两个交易所差 {r["spread_q"]:.0f} 基点' for r in got if r.get("venues", 0) >= 2 and r["spread_q"] > bond_tol(r)]
    one = [r["sym"] for r in got if r.get("venues", 0) < 2]
    tv = [r for r in got if r.get("tv_y")]
    tvbad = [f'{r["sym"]} 自算 {r["y"]:.2f}% vs TV {r["tv_y"]:.2f}%' for r in tv if abs(r["y"] - r["tv_y"]) > 0.15]
    dates = sorted({r["qdate"] for r in got if r.get("qdate")})
    return ("报价日 " + "、".join(dates) + "；" if dates else "") +         f'{sum(1 for r in got if r.get("venues", 0) >= 2)} 家有第二个交易所核对' + (f'（{"、".join(bad)}）' if bad else "（收益率差都在容许范围：≤30 基点，高收益债 ≤ 收益率的 5%）") +         (f'；只有一个报价：{"、".join(one)}' if one else "") +         (f'；TradingView 也给了 {len(tv)} 家收益率' + (f'，不一致：{"、".join(tvbad)}' if tvbad else "，和自算一致") if tv else "")


def credit_html(cr, hist, today):
    td = 'style="padding:5px 6px;border-bottom:1px solid #eee;white-space:nowrap;"'
    th = 'style="padding:5px 6px;background:#f5f5f5;text-align:left;font-weight:600;border-bottom:1px solid #ddd;white-space:nowrap;"'
    # 约一周前（5 个记录日之前）的利差，同一只债券才比较
    dates = sorted({h["date"] for h in hist if h["date"] != str(today) and h["date"] != cr.get("stale")})
    ref = dates[-5] if len(dates) >= 5 else (dates[0] if dates else None)
    old = {(h["sym"], h["bond"]): float(h["spread_bp"]) for h in hist if h["date"] == ref}
    body = ""
    for r in cr["rows"]:
        if not r.get("y"):
            body += f'<tr><td {td}>{tv_link(r["sym"], None, r["sym"])} {r["zh"]}</td><td {td} colspan="6" style="color:#aaa;">今天取不到债券报价</td></tr>'
            continue
        sp = r["spread"]
        lvl = ("#2E7D32", "很低") if sp < 80 else ("#555", "正常") if sp < 150 else ("#E65100", "偏高") if sp < 400 else ("#C62828", "高（高收益级）")
        o = old.get((r["sym"], r["desc"]))
        chg = ""
        if o is not None:
            d = sp - o
            chg = f'<span style="color:{"#C62828" if d > 0 else "#2E7D32" if d < 0 else "#555"};">{d:+.0f}</span>'
            if d >= 25:
                chg += ' <b style="color:#C62828;">扩大</b>'
        px_txt = "—" if r.get("px") is None else f'{r["px"]:.1f}'
        body += (f'<tr><td {td}>{tv_link(r["sym"], None, r["sym"])} {r["zh"]}</td>'
                 f'<td {td}>{r["short"]}</td>'
                 f'<td {td}>{px_txt}</td><td {td}><b>{r["y"]:.2f}%</b></td><td {td}>{r["ust"]:.2f}%</td>'
                 f'<td {td}><b style="color:{lvl[0]};">{sp:.0f} 基点</b> <span style="color:#888;font-size:11px;">{lvl[1]}</span></td>'
                 f'<td {td}>{chg or "—"}</td></tr>')
    tbl = (f'<div style="overflow-x:auto;"><table style="width:100%;border-collapse:collapse;font-size:12.5px;">'
           f'<tr><th {th}>公司</th><th {th}>债券（约 10 年期）</th><th {th}>价格</th><th {th}>收益率</th><th {th}>同期美债</th>'
           f'<th {th}>信用利差</th><th {th}>利差一周变化（基点）</th></tr>{body}</table></div>')
    ig = [r for r in cr["rows"] if r.get("y") and r["sym"] not in ("ORCL", "CRWV")]
    lines = []
    if ig:
        avg = sum(r["spread"] for r in ig) / len(ig)
        lines.append(f"六家评级 AAA 至 AA 级的科技巨头（微软、苹果、Alphabet、亚马逊、Meta、英伟达）平均利差 <b>{avg:.0f} 基点</b>。")
    o = next((r for r in cr["rows"] if r["sym"] == "ORCL" and r.get("y")), None)
    c = next((r for r in cr["rows"] if r["sym"] == "CRWV" and r.get("y")), None)
    if o:
        lines.append(f"甲骨文为 AI 数据中心大量借债，利差 <b>{o['spread']:.0f} 基点</b>" + (f"，比科技巨头平均高 {o['spread'] - avg:.0f} 基点" if ig else "") + "。")
    if c:
        lines.append(f"CoreWeave（AI 算力租赁，高收益级）" + (f"债券价格 {c['px']:.0f}、" if c.get("px") else "") + f"收益率 <b>{c['y']:.1f}%</b>，利差 {c['spread']:.0f} 基点。"
                     + ("价格远低于 100 代表市场担心它的还款能力。" if c.get("px") else "收益率这么高代表市场担心它的还款能力。"))
    # 整体信用市场
    mk = []
    for sid, zh in FRED:
        f = cr["fred"].get(sid)
        if f:
            mk.append(f'<li>{zh}（ICE BofA）：<b>{f["v"] * 100:.0f} 基点</b>（{f["date"]}），1 个月前 {f["m1"] * 100:.0f}，'
                      f'过去 5 年范围 {f["lo"] * 100:.0f}–{f["hi"] * 100:.0f}</li>')
    e = cr["etf"]
    if e:
        rel = e["HYG"]["m1"] - e["IEF"]["m1"]
        mk.append(f'<li>高收益债 ETF（HYG）近 1 个月 {e["HYG"]["m1"]:+.1f}%，国债 ETF（IEF）{e["IEF"]["m1"]:+.1f}%，差 <b style="color:{"#C62828" if rel < -1 else "#2E7D32" if rel > 0 else "#555"};">{rel:+.1f} 点</b>'
                  f'（明显跑输代表市场在避开违约风险）；投资级债 ETF（LQD）{e["LQD"]["m1"]:+.1f}%。</li>')
    curve = "、".join(f"{y} 年 {v:.2f}%" for y, v in cr["curve"])
    qd = sorted({r["qdate"] for r in cr["rows"] if r.get("qdate")})
    qdates = f"报价日：{'、'.join(qd)}。" if qd else ""
    stale_box = (f'<div style="margin:0 0 8px;padding:8px 12px;background:#FDECEA;border-left:4px solid #C62828;color:#C62828;font-size:13px;font-weight:600;">'
                 f'⚠ 今天取不到债券报价（TradingView 债券选股器从 2026-11-12 起不理会筛选条件，只回传固定的欧洲债券）。'
                 f'下面的收益率和利差是 <b>{cr["stale"]}</b> 的数据，「同期美债」按当天利差倒推；每天仍会再试，恢复后自动换回当天数据。</div>') if cr.get("stale") else ""
    return f"""<h3 style="margin:22px 0 6px;">信用市场 · 科技与 AI 公司债券</h3>
{stale_box}<p style="margin:0 0 6px;font-size:13px;line-height:1.6;">{"<br>".join(lines)}</p>{tbl}
<ul style="margin:8px 0 0;padding-left:20px;font-size:13px;line-height:1.6;">{"".join(mk)}</ul>
<p style="margin:6px 0 0;font-size:11px;color:#777;line-height:1.5;">信用利差 = 公司债收益率 − 同年期美国国债收益率（美债曲线：{curve}），越高代表市场要求的违约补偿越多；
利差在短时间内明显扩大，往往比股价更早反映公司的债务压力。债券报价来自 TradingView（美国 FINRA 成交价，延迟约 4 小时；德国交易所报价用来核对），到期收益率按价格、票息、到期日自己计算（每半年付息）；
每家公司固定同一只约 10 年期的普通债（CoreWeave 是 2032 年到期、只在欧洲交易的 RegS 债，用德国交易所报价）。{qdates}
<b>违约率</b>：Moody's、S&amp;P 等的违约率是付费数据，这里没有，改用利差反映市场对违约风险的看法。</p>"""


def ret(c, n):
    return c[-1] / c[-1 - n] - 1 if len(c) > n else None


def sparkline(vals, w=90, h=22, col=None):
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1
    pts = " ".join(f"{i * w / (len(vals) - 1):.1f},{h - 2 - (v - lo) / span * (h - 4):.1f}" for i, v in enumerate(vals))
    col = col or ("#2E7D32" if vals[-1] >= vals[0] else "#C62828")
    return (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" style="vertical-align:middle;">'
            f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="1.5"/></svg>')


def sectors(spy):
    """行业 ETF 追踪：涨跌幅、均线位置、相对 SPY 强弱（RS）、排名变化。"""
    spy_by_date = {r["date"]: r["c"] for r in spy["rows"]}
    sc = [r["c"] for r in spy["rows"]]
    year = spy["date"].year
    out = []
    for sym, zh, kind in SECTORS:
        rows = daily(sym)
        c = [r["c"] for r in rows]
        m = {k: sma(c, k) for k in (20, 50, 200)}
        ytd_base = next((rows[i - 1]["c"] for i in range(1, len(rows)) if rows[i]["date"].year == year), None)
        # RS 线 = ETF ÷ SPY（按日期对齐，最近 63 个交易日）
        ratio = [r["c"] / spy_by_date[r["date"]] for r in rows if r["date"] in spy_by_date][-63:]
        m1, s1 = ret(c, 21), ret(sc, 21)
        m3, s3 = ret(c, 63), ret(sc, 63)
        trend = ("强势" if c[-1] > m[50] > m[200] and m[50] > sma(c, 50, 5)
                 else "弱势" if c[-1] < m[200] else "转弱" if c[-1] < m[50] else "整理")
        out.append(dict(sym=sym, zh=zh, kind=kind, date=rows[-1]["date"], close=c[-1], d1=ret(c, 1), w1=ret(c, 5),
                        m1=m1, m3=m3, ytd=c[-1] / ytd_base - 1 if ytd_base else None,
                        rs1=(1 + m1) / (1 + s1) - 1, rs3=(1 + m3) / (1 + s3) - 1,
                        a20=c[-1] > m[20], a50=c[-1] > m[50], a200=c[-1] > m[200], trend=trend,
                        rs_high=ratio[-1] >= max(ratio), rs_low=ratio[-1] <= min(ratio), ratio=ratio))
    out.sort(key=lambda x: -x["m1"])
    for i, x in enumerate(out, 1):
        x["rank"] = i
    return out


def tv_check(sec):
    """收盘价交叉核对：Yahoo vs TradingView（相差 > 1.5% 视为不一致）。"""
    try:
        body = {"symbols": {"tickers": [f"AMEX:{x['sym']}" for x in sec]}, "columns": ["name", "close"]}
        tv = {d["d"][0]: d["d"][1] for d in http_json(SCAN, body)["data"]}
    except Exception as e:
        return f"无法连接 TradingView 核对（{type(e).__name__}）", False
    bad = [x["sym"] for x in sec if not tv.get(x["sym"]) or abs(tv[x["sym"]] / x["close"] - 1) > 0.015]
    ok = len(sec) - len(bad)
    return (f"{ok}/{len(sec)} 个行业 ETF 收盘价与 TradingView 一致" + (f"；不一致：{'、'.join(bad)}" if bad else "")), not bad


def load_sector_hist():
    if not os.path.exists(SECTOR_HIST):
        return []
    with open(SECTOR_HIST, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def save_sector_hist(sec, hist):
    today = str(sec[0]["date"])
    if any(h["date"] == today for h in hist):
        return
    new = not os.path.exists(SECTOR_HIST)
    with open(SECTOR_HIST, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["date", "sym", "close", "m1", "rs1", "rank"])
        for x in sorted(sec, key=lambda x: x["sym"]):
            w.writerow([today, x["sym"], round(x["close"], 2), round(x["m1"] * 100, 2), round(x["rs1"] * 100, 2), x["rank"]])


def sector_prev_rank(sec, hist):
    """上一个交易日的排名（同一天重跑时跳过当天）。"""
    today = str(sec[0]["date"])
    dates = sorted({h["date"] for h in hist if h["date"] != today})
    if not dates:
        return {}, None
    last = dates[-1]
    return {h["sym"]: int(h["rank"]) for h in hist if h["date"] == last}, last


def sector_html(sec, prev_rank, prev_date, check, check_ok):
    td = 'style="padding:5px 6px;border-bottom:1px solid #eee;white-space:nowrap;"'
    th = 'style="padding:5px 6px;background:#f5f5f5;text-align:left;font-weight:600;border-bottom:1px solid #ddd;white-space:nowrap;"'
    ok = lambda b: '<span style="color:#2E7D32;">✔</span>' if b else '<span style="color:#C62828;">✘</span>'

    def pc(v):
        if v is None:
            return "—"
        c = "#2E7D32" if v > 0 else "#C62828" if v < 0 else "#555"
        return f'<span style="color:{c};">{v * 100:+.1f}%</span>'

    tcol = {"强势": "#2E7D32", "整理": "#555", "转弱": "#B26A00", "弱势": "#C62828"}
    kcol = {"进攻": "#1565C0", "防守": "#6A1B9A", "其他": "#555"}
    rows = ""
    for x in sec:
        pr = prev_rank.get(x["sym"])
        mv = ("" if pr is None else '<span style="color:#888;">—</span>' if pr == x["rank"] else
              f'<span style="color:{"#2E7D32" if pr > x["rank"] else "#C62828"};font-size:11px;">'
              f'{"▲" if pr > x["rank"] else "▼"}{abs(pr - x["rank"])}</span>')
        flag = (' <span title="RS 线创 3 个月新高" style="color:#2E7D32;font-size:11px;">RS新高</span>' if x["rs_high"] else
                ' <span title="RS 线创 3 个月新低" style="color:#C62828;font-size:11px;">RS新低</span>' if x["rs_low"] else "")
        rows += (f'<tr><td {td}>{x["rank"]} {mv}</td>'
                 f'<td {td}>{tv_link(x["sym"])}<br><span style="font-size:11px;color:#666;">{x["zh"]} · '
                 f'<span style="color:{kcol[x["kind"]]};">{x["kind"]}</span></span></td>'
                 f'<td {td}>{x["close"]:.2f}</td><td {td}>{pc(x["d1"])}</td><td {td}>{pc(x["w1"])}</td>'
                 f'<td {td}><b>{pc(x["m1"])}</b></td><td {td}>{pc(x["m3"])}</td><td {td}>{pc(x["ytd"])}</td>'
                 f'<td {td}>{pc(x["rs1"])}{flag}</td><td {td}>{sparkline(x["ratio"])} {tv_rs_link(x["sym"])}</td>'
                 f'<td {td}>{ok(x["a20"])}{ok(x["a50"])}{ok(x["a200"])}</td>'
                 f'<td {td}><span style="color:{tcol[x["trend"]]};font-weight:600;">{x["trend"]}</span></td></tr>')
    avg = lambda k: sum(x["m1"] for x in sec if x["kind"] == k) / max(1, sum(1 for x in sec if x["kind"] == k))
    off, dfn = avg("进攻"), avg("防守")
    lead = "、".join(f'{x["zh"]}（{x["m1"] * 100:+.1f}%）' for x in sec[:3])
    lag = "、".join(f'{x["zh"]}（{x["m1"] * 100:+.1f}%）' for x in sec[-3:])
    strong = sum(1 for x in sec if x["trend"] == "强势")
    above50 = sum(1 for x in sec if x["a50"])
    tilt = ("进攻型行业领先，资金偏向冒险（有利于成长股突破）" if off - dfn > 0.01 else
            "防守型行业领先，资金偏向避险（小心追高）" if dfn - off > 0.01 else "进攻与防守行业表现相近")
    return f"""<h3 style="margin:22px 0 6px;">行业指数追踪（11 个 SPDR 行业 ETF，按近 1 月涨幅排名）</h3>
<p style="margin:0 0 6px;font-size:13px;line-height:1.6;"><b>领涨：</b>{lead}<br><b>落后：</b>{lag}<br>
<b>进攻 vs 防守（近 1 月平均）：</b>{off * 100:+.1f}% vs {dfn * 100:+.1f}% → {tilt}<br>
<b>强势行业：</b>{strong}/11 · <b>站上 50 天线：</b>{above50}/11</p>
<div style="overflow-x:auto;"><table style="width:100%;border-collapse:collapse;font-size:12.5px;">
<tr><th {th}>排名</th><th {th}>行业</th><th {th}>收盘</th><th {th}>当日</th><th {th}>1周</th><th {th}>1月</th><th {th}>3月</th>
<th {th}>今年</th><th {th}>RS 1月</th><th {th}>RS 线（3个月）</th><th {th}>20/50/200天</th><th {th}>趋势</th></tr>
{rows}</table></div>
<p style="margin:6px 0 0;font-size:11px;color:#777;line-height:1.5;">排名箭头 = 与 {prev_date or "上一个交易日"} 相比的排名变化。
RS 1月 = 行业近 1 月涨幅相对 SPY 的超额表现；RS 线 = ETF ÷ SPY，向上代表跑赢大盘（J Law：领导股多出自 RS 领先的行业）。
趋势：强势 = 收盘 &gt; 50 天线 &gt; 200 天线且 50 天线向上；整理 = 在 50 天线上但未全部满足；转弱 = 跌破 50 天线；弱势 = 跌破 200 天线。
</p>"""


def bt_note(spy, qqq):
    """K线形态回测（回测/K线形态，约 2,250 只美股 2005-10 → 2026-10，20 年）给出的环境提示。固定文字，数字来自回测，不用 AI。
    回测里的"大盘熊市" = SPY 收盘在 200 天线下。数字来源：stats20.json、stats220.json、crash20.json、exit_trades20（逐笔）。"""
    below = [x["sym"] for x in (spy, qqq) if x["close"] < x["sma"][200]]
    if "SPY" in below:
        head = "SPY 在 200 天线下（回测里的「熊市环境」）"
        body = ("20 年回测里，这种环境下买突破 50 日高点、回踩 20 天线、上升趋势内包线，之后 60 天平均<b>比同一天随便买一只股票少赚约 1–1.5%</b>（每投入 $1 万少赚约 $100–150）；"
                "高位出现看跌K线（看跌关键反转日、平顶、上吊线、射击之星）的股票，之后 60 天平均<b>比其他股票少涨约 0.7–1%</b>，减仓是对的。"
                "低位放量长下影在这种环境下比同期买 SPY 多赚，但<b>主要来自 2008-01、2020-03、2025-04 三次大恐慌</b>，拿掉这三个月就没有优势；"
                "要做就第二天开盘买、收盘比买价跌 15% 才卖、最多拿 60 天，仓位要小。")
    elif below:
        head = f"{'、'.join(below)} 在 200 天线下，SPY 仍在线上"
        body = ("回测只用 SPY 分环境，所以统计上还不算「熊市环境」（这和上面体温计的灯号是两回事，体温计也看 QQQ）；但科技股已转弱，买突破 / 回踩时只做个股趋势完好、相对强度高的；"
                "原本强势的股票 5 天跌超 30% 后，20 年里 60 天后排在正中间的那只只涨约 5%、56% 会上涨，跟随便买差不多（跌到退市的不在样本里，实际更差），不要把「跌很多」当买入理由。")
    else:
        head = "SPY、QQQ 都在 200 天线上（回测里的「牛市环境」）"
        body = ("20 年回测里，个股上升趋势 + 放量（≥1.5 倍）的光头光脚大阳线、向上跳空缺口，之后 60 天平均<b>比同一天随便买一只股票多赚约 0.6%–1.1%</b>（每投入 $1 万多赚约 $60–110）；"
                "放量（≥2 倍）突破 50 日高点（个股升势）是 20 年里最稳的进场：第二天开盘买、<b>收盘比买价跌 15% 才卖、拿约 60 天</b>，"
                "平均每笔比同期买 SPY 多赚约 0.55%（每 $1 万约 $55）；开盘离突破点 5% 以上的反而比较好，但止损更远、仓位要小。止损贴着突破K线最低点、拿 20 天就卖，优势会消失。"
                "单根反转K线（吞没、锤子、孕线、平底）几乎没有优势。")
    common = "另外，70 种有方向的形态里有 67 种「等下一根K线确认后才买」，60 天收益反而较差（入场价变差）。"
    html = (f'<details class="fold" style="margin-top:8px;font-size:13px;line-height:1.6;background:#fff;border:1px dashed #bbb;border-radius:6px;padding:6px 10px;">'
            f'<summary style="cursor:pointer;">📊 <b>K线形态回测提示：</b>{head}（点开看）</summary><div style="margin-top:6px;">{body}{common}'
            f'<span style="color:#888;font-size:11px;">（约 2,250 只美股 2005–2026 的统计平均，不是个股预测；详见仓库 回测/K线形态。）</span></div></details>')
    md = f"**K线形态回测提示**：{head}。{body.replace('<b>', '').replace('</b>', '')}{common}（统计平均，详见 回测/K线形态）"
    return html, md


def load_hist():
    if not os.path.exists(HIST):
        return []
    with open(HIST, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def build_html(today, state, prev_state, advice, spy, qqq, n, b50, b200, s2, prev, red, yellow, bottom, near, sec_html="", fear="", credit_part="", bt_html=""):
    """邮件友好的 HTML（全部内联样式，浅色背景）。"""
    col = {"🔴": ("#C62828", "#FDECEA"), "🟡": ("#B26A00", "#FFF4E0"), "🟢": ("#2E7D32", "#E8F5E9")}[state[0]]
    td = 'style="padding:6px 8px;border-bottom:1px solid #eee;"'
    th = 'style="padding:6px 8px;background:#f5f5f5;text-align:left;font-weight:600;border-bottom:1px solid #ddd;"'
    ok = lambda b: '<span style="color:#2E7D32;">✔</span>' if b else '<span style="color:#C62828;">✘</span>'

    def delta(cur, key, fmt):
        if not prev:
            return ""
        d = cur - float(prev[key])
        c = "#2E7D32" if d > 0 else "#C62828" if d < 0 else "#777"
        return f' <span style="color:{c};font-size:12px;">({d:+{fmt}} vs {prev["date"]})</span>'

    rows = ""
    for x in (spy, qqq):
        s = x["sma"]
        rows += (f'<tr><td {td}>{tv_link(x["sym"])}</td><td {td}>{x["close"]:.2f}</td>'
                 f'<td {td}>{x["chg1d"]*100:+.1f}%</td><td {td}>{x["perf1m"]*100:+.1f}%</td>'
                 f'<td {td}>{ok(x["close"] > s[20])}</td><td {td}>{ok(x["close"] > s[50])}</td><td {td}>{ok(x["close"] > s[200])}</td>'
                 f'<td {td}>{"向上" if x["sma50_up"] else "向下"}</td>'
                 f'<td {td}><span style="color:{"#C62828" if len(x["dist"]) >= 4 else "#333"};">{len(x["dist"])}</span></td></tr>')
    sig = ""
    if red:
        sig += '<h3 style="color:#C62828;margin:18px 0 6px;">🔴 血汗钱信号</h3><ul style="margin:0;padding-left:20px;">' + "".join(f"<li>{t}</li>" for t in red) + "</ul>"
    if yellow:
        sig += '<h3 style="color:#B26A00;margin:18px 0 6px;">🟡 警戒信号</h3><ul style="margin:0;padding-left:20px;">' + "".join(f"<li>{t}</li>" for t in yellow) + "</ul>"
    bot = "".join(f"<li>{ok(b)} {t}</li>" for t, b in bottom)
    stocks = "".join(f'<tr><td {td}>{tv_link(r[0], r[5])}</td><td {td}>{r[1]:.2f}</td><td {td}>{r[3]:.0f}%</td><td {td}>{r[4]}</td></tr>' for r in near)
    change = (f'<div style="margin-top:8px;font-size:15px;font-weight:600;">⚠ 状态改变：{prev_state} → {state}</div>' if prev_state else "")
    return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>大盘体温计 {today}</title></head>
<body style="margin:0;padding:0;background:#f4f5f7;font-family:Arial,'Microsoft YaHei',sans-serif;color:#222;">
<div style="max-width:960px;margin:0 auto;padding:16px;">
<div style="background:#fff;border-radius:8px;overflow:hidden;border:1px solid #e3e3e3;">
<div style="background:{col[1]};border-left:6px solid {col[0]};padding:16px 18px;">
<div style="font-size:13px;color:#555;">J Law 大盘体温计 · 美股收盘 {today}</div>
<div style="font-size:26px;font-weight:700;color:{col[0]};margin-top:4px;">{state}</div>{change}
<div style="margin-top:6px;font-size:13px;line-height:1.6;color:#444;">这是 J Law 大盘灯（分项）。今天买不买看页面最上面的最终灯号。</div></div>
<div style="padding:16px 18px;font-size:14px;line-height:1.6;">
<table style="width:100%;border-collapse:collapse;font-size:13px;">
<tr><th {th}>指数</th><th {th}>收盘</th><th {th}>当日</th><th {th}>近1月</th><th {th}>20天</th><th {th}>50天</th><th {th}>200天</th><th {th}>50线</th><th {th}>出货日</th></tr>
{rows}</table>
<p style="margin:14px 0 4px;"><b>市场宽度</b>（{n} 只市值 ≥100 亿美元的美股）：<b>{b50:.1f}%</b> 在 50 天线之上{delta(b50, "above50", ".1f")}，{b200:.1f}% 在 200 天线之上</p>
<p style="margin:4px 0;"><b>JLaw Stage 2 筛出</b>：<b>{s2}</b> 只{delta(s2, "stage2", ".0f")} <span style="color:#777;font-size:12px;">（个股名单在「每日选股」第 8 段）</span></p>
{sig}
<h3 style="margin:18px 0 6px;">见底 / 转强信号</h3><ul style="margin:0;padding-left:20px;list-style:none;">{bot}</ul>
<!--POS-->
{sec_html}
{fear}
{credit_part}

<p style="margin:14px 0 0;font-size:12px;color:#555;">📈 点指数、行业 ETF 或股票代码会在新分页打开 TradingView 日线图；「RS 图」打开该行业 ÷ SPY 的相对强弱图。</p>
</div>
<div style="padding:12px 18px;background:#fafafa;border-top:1px solid #eee;font-size:11px;color:#888;line-height:1.5;">
规则（本站自己定的程序近似，参考 J Law 课程；他本人没有给这些具体门槛）：🔴 = 指数在 50 天线下且 50 天线向下 / 跌破 200 天线 / 50 天线 &lt; 200 天线 / 宽度 &lt; 40%；🟡 = 近 20 日 ≥4 个出货日、突兀大跌或跳空低开、3 个月最大跌幅、跌破 20 或 50 天线、宽度 &lt; 50%、宽度背驰。出货日 = 下跌 ≥0.2% 且成交量高于前一日（排除四巫日）。宽度为大型股近似值。<br>仅供学习，不构成投资建议。</div>
</div></div></body></html>"""


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    os.makedirs(REPORT_DIR, exist_ok=True)
    spy, qqq = analyse("SPY"), analyse("QQQ")
    n, b50, b200 = breadth()
    s2, near = stage2_count()
    sec = sectors(spy)
    fng = fear_greed()
    chist = load_credit_hist()
    try:
        cr = credit(spy["date"], chist)
    except Exception as e:
        print("信用市场取不到：", type(e).__name__, e, file=sys.stderr)
        cr = None
    try:
        vix = vix_stats()
    except Exception:
        vix = None
    check, check_ok = tv_check(sec)
    shist = load_sector_hist()
    prev_rank, prev_rdate = sector_prev_rank(sec, shist)
    hist = load_hist()
    today_str = str(spy["date"])
    past = [h for h in hist if h["date"] != today_str]      # 同一天重跑时，和上一个交易日比较
    prev = past[-1] if past else None
    # 背驰：指数在 20 日高位，但 50 天线以上比例比 10 个记录前低 5 个百分点以上
    old = hist[-10] if len(hist) >= 10 else None
    diverge = bool(old and spy["high20"] and b50 < float(old["above50"]) - 5)

    red, yellow = [], []
    for x in (spy, qqq):
        s = x["sma"]
        if x["close"] < s[50] and not x["sma50_up"]:
            red.append(f'{x["sym"]} 在 50 天线下方且 50 天线向下')
        if x["close"] < s[200]:
            red.append(f'{x["sym"]} 跌破 200 天线')
        if not x["cross"]:
            red.append(f'{x["sym"]} 50 天线低于 200 天线（10 周线 < 40 周线）')
        if len(x["dist"]) >= 4:
            yellow.append(f'{x["sym"]} 近 20 日有 {len(x["dist"])} 个出货日')
        if x["abnormal"]:
            yellow.append(f'{x["sym"]} 近 10 日出现突兀大跌/跳空低开：' + "、".join(f"{d:%m-%d}({p}%)" for d, p in x["abnormal"]))
        if x["worst_recent"]:
            yellow.append(f'{x["sym"]} 近 5 日出现 3 个月来最大单日跌幅')
        if x["close"] < s[50] and x["sma50_up"]:
            yellow.append(f'{x["sym"]} 跌破 50 天线（50 天线仍向上）')
        elif x["close"] < s[20]:
            yellow.append(f'{x["sym"]} 跌破 20 天线')
    if b50 < 40:
        red.append(f"市场宽度弱：只有 {b50:.0f}% 的大型股在 50 天线之上")
    elif b50 < 50:
        yellow.append(f"市场宽度偏弱：{b50:.0f}% 的大型股在 50 天线之上")
    if diverge:
        yellow.append("背驰：指数在 20 日高位，但站上 50 天线的股票比例下降")

    state = "🔴 血汗钱" if red else ("🟡 警戒" if yellow else "🟢 躺赚")
    advice = {"🔴 血汗钱": "以现金为主、冬眠；只观察逆市走强的股票（下一轮领导股候选），不追反弹。",
              "🟡 警戒": "减仓、提高标准：只做形态最紧、优势最多的股票，单笔风险减半；有利润的持仓收紧止损。",
              "🟢 躺赚": "积极操作：按检查清单 D 在突破点买入领导股，顺手时逐步加大仓位。"}[state]

    # 见底 / 转强信号（血汗钱或警戒时参考）
    bottom = [("SPY 自 3 个月低点反弹 ≥ 10%（J Law 说的是短时间急弹；这里不限时间）", spy["rebound"] >= 0.10),
              ("SPY 50 天线在 200 天线之上（10 周 > 40 周）", spy["cross"]),
              ("SPY 200 天线向上（40 周线走平或向上）", spy["sma200_up"]),
              ("≥ 70% 大型股在 50 天线之上（广泛参与）", b50 >= 70),
              ("JLaw Stage 2 筛出 ≥ 150 只（大量个股出现买点）", s2 >= 150)]

    bt_html, bt_md = bt_note(spy, qqq)
    today = spy["date"]
    changed = prev and prev["state"] != state
    lines = [f"# 大盘体温计 {today}", "",
             f"## 状态：{state}" + ("（⚠ 状态改变：上次是 " + prev["state"] + "）" if changed else ""), "",
             f"**建议**：{advice}", "", bt_md, "",
             "| 指数 | 收盘 | 当日 | 近1月 | 20天线 | 50天线 | 200天线 | 50线方向 | 出货日(20日) |",
             "|---|---|---|---|---|---|---|---|---|"]
    for x in (spy, qqq):
        s = x["sma"]
        pos = lambda m: ("上方 ✔" if x["close"] > m else "下方 ✘")
        lines.append(f'| {x["sym"]} | {x["close"]:.2f} | {x["chg1d"]*100:+.1f}% | {x["perf1m"]*100:+.1f}% | {pos(s[20])} | '
                     f'{pos(s[50])} | {pos(s[200])} | {"向上" if x["sma50_up"] else "向下"} | {len(x["dist"])} |')
    lines += ["", f"**市场宽度**（{n} 只市值 ≥ 100 亿美元的美股）：{b50:.1f}% 在 50 天线之上，{b200:.1f}% 在 200 天线之上",
              f"**JLaw Stage 2 筛出**：{s2} 只（数量越多市况越好；熊市时可能只有几十只）", ""]
    if red:
        lines += ["### 🔴 血汗钱信号"] + [f"- {t}" for t in red] + [""]
    if yellow:
        lines += ["### 🟡 警戒信号"] + [f"- {t}" for t in yellow] + [""]
    lines += ["### 见底 / 转强信号（8 大见底信号的可自动部分）"] + [f"- {'✔' if ok else '✘'} {t}" for t, ok in bottom] + [""]
    lines += ["### 恐惧指数", "",
              f'- CNN 恐惧与贪婪：{fng["score"]:.0f}（{FNG_ZH.get(fng["rating"], fng["rating"])}）' if fng else "- CNN 恐惧与贪婪：今天取不到",
              f'- VIX：{vix["close"]:.2f}' if vix else "- VIX：今天取不到", ""]
    lines += ["### 行业指数追踪（按近 1 月涨幅排名）", "",
              "| 排名 | 行业 | 收盘 | 当日 | 1周 | 1月 | 3月 | 今年 | RS 1月 | 趋势 |", "|---|---|---|---|---|---|---|---|---|---|"]
    f1 = lambda v: "—" if v is None else f"{v * 100:+.1f}%"
    lines += [f'| {x["rank"]} | {x["sym"]} {x["zh"]} | {x["close"]:.2f} | {f1(x["d1"])} | {f1(x["w1"])} | {f1(x["m1"])} | '
              f'{f1(x["m3"])} | {f1(x["ytd"])} | {f1(x["rs1"])} | {x["trend"]} |' for x in sec]
    lines += ["", f"数据核对：{check}", ""]
    if near:
        lines += ["### 离 52 周高点 5% 以内的 Stage 2 股票（前 15，按 6 个月涨幅）", "",
                  "| 股票 | 收盘 | 6个月涨幅 | 板块 |", "|---|---|---|---|"]
        lines += [f"| {r[0]} | {r[1]:.2f} | {r[3]:.0f}% | {r[4]} |" for r in near]
        lines.append("")
    lines += ["---", "规则（本站自己定的程序近似，参考 J Law 课程；他本人没有给这些具体门槛）：🔴 = 指数在 50 天线下且 50 天线向下 / 跌破 200 天线 / 50 天线 < 200 天线 / 宽度 < 40%；"
              "🟡 = 近 20 日 ≥4 个出货日、突兀大跌或跳空低开、3 个月最大跌幅、跌破 20 或 50 天线、宽度 < 50%、宽度背驰。",
              "出货日 = 下跌 ≥0.2% 且成交量高于前一日（排除四巫日）。宽度为大型股近似值。仅供学习，不构成投资建议。"]
    path = os.path.join(REPORT_DIR, f"{today}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    html_path = os.path.join(REPORT_DIR, f"{today}.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(build_html(today, state, changed and prev["state"], advice, spy, qqq, n, b50, b200, s2, prev,
                           red, yellow, bottom, near, sector_html(sec, prev_rank, prev_rdate, check, check_ok), fear_html(fng, vix),
                           credit_html(cr, chist, spy["date"]) if cr else "", bt_html))
    if cr:
        save_credit_hist(spy["date"], cr, chist)
    save_sector_hist(sec, shist)

    # 同一天重跑时改写那一行（以前只在没有那天时才加，早跑的错数字会一直留着；这份 CSV 是最终灯号、背驰信号的来源）
    HEAD = ["date", "state", "spy", "qqq", "above50", "above200", "spy_dist", "qqq_dist", "stage2"]
    row = [str(today), state, round(spy["close"], 2), round(qqq["close"], 2), round(b50, 1), round(b200, 1),
           len(spy["dist"]), len(qqq["dist"]), s2]
    keep = [[h.get(k, "") for k in HEAD] for h in hist if h["date"] != str(today)]
    with open(HIST, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(HEAD)
        w.writerows(sorted(keep + [row], key=lambda r: str(r[0])))
    gaps = sorted(set(missing_sessions([r["date"] for r in spy["rows"]])) | set(missing_sessions([r["date"] for r in qqq["rows"]])))
    # 各段的数据日期（每日报告在每段标题下显示「数据：… · 取得：…」）
    et5 = dt.timezone(dt.timedelta(hours=-5))
    qd = sorted({r["qdate"] for r in cr["rows"] if r.get("qdate")}) if cr else []
    asof = {"恐惧指数": "、".join(x for x in ((f"CNN {fng['time'].astimezone(et5):%m-%d %H:%M} 美东" if fng and fng.get("time") else ""),
                                            (f"VIX 最新 {vix['date']}" if vix else "")) if x) or f"美股收盘 {today}",
            "信用市场": (f"沿用 {cr['stale']} 的债券数据" if cr and cr.get("stale") else ("债券报价 " + "、".join(qd) if qd else f"美股收盘 {today}"))
                        + f" · 美债收益率最新",
            "行业指数追踪": f"美股收盘 {today}（TradingView 核对）"}
    print(json.dumps({"date": str(today), "asof": asof, "state": state, "changed": bool(changed), "report": path, "html": html_path,
                      "red": red, "yellow": yellow, "above50": round(b50, 1), "stage2": s2,
                      "spy": dict(close=round(spy["close"], 2), sma200=round(spy["sma"][200], 2), chg=round(spy["chg1d"] * 100, 2)),
                      "qqq": dict(close=round(qqq["close"], 2), sma200=round(qqq["sma"][200], 2), chg=round(qqq["chg1d"] * 100, 2)),
                      "sectors": [x["sym"] for x in sec], "sector_check": check,
                      "fear": round(fng["score"]) if fng else None, "vix": round(vix["close"], 2) if vix else None,
                      "checks": [dict(name="SPY / QQQ 日线有没有缺一天", ok=not gaps, critical=bool(gaps),
                                      detail=(f"Yahoo 缺 {'、'.join(str(d) for d in gaps)} 那一天，均线和灯号会算错，这次不更新网站" if gaps
                                              else "最近 15 天的交易日都齐全")),
                                 dict(name="行业 ETF 收盘价（Yahoo vs TradingView）", ok=check_ok, critical=False, detail=check),
                                 dict(name="科技 / AI 债券报价", ok=bool(cr) and not cr.get("stale") and bond_ok(cr["rows"]), critical=False,
                                      detail=("取不到" if not cr else f'今天取不到，页面沿用 {cr["stale"]} 的数据' if cr.get("stale") else
                                              f'{sum(1 for r in cr["rows"] if r.get("y"))}/{len(cr["rows"])} 家取到；' + bond_check_txt(cr["rows"]))),
                                 dict(name="整体信用利差（FRED）", ok=bool(cr) and all(cr["fred"].values()), critical=False,
                                      detail=("取到" if cr and all(cr["fred"].values()) else "FRED 取不到，改用 HYG / IEF 走势")),
                                 dict(name="CNN 恐惧贪婪指数", ok=bool(fng), critical=False,
                                      detail=f'{fng["score"]:.0f}（{fng["time"]:%m-%d}）' if fng else "取不到，只显示 VIX"),
                                 dict(name="VIX", ok=bool(vix) and (not fng or abs(fng["vix"] / vix["close"] - 1) <= 0.03), critical=False,
                                      detail=(f'Yahoo {vix["close"]:.2f}' + (f' / CNN {fng["vix"]:.2f}' if fng else "")) if vix else "取不到")]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
