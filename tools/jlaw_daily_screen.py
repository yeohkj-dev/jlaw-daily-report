"""J Law 每日选股 —— 两种形态：「VCP 突破」与「动能后 META 回调」。

依据 TTT 课程、检查清单 D，以及 J Law 2026 年 Chart Fanatics 访问（多重优势交易系统）：
  * 先有动能（催化剂带动的大涨 + 大成交量），再等低量回调到「突破位 + 10/20 天线 + 趋势线」重叠的 META 区间
  * 止损 3–5%，目标 5R；单笔风险约账户 0.35%
  * 成交额：日均成交额 ≥ 1 亿美元；≥ 10 亿代表机构大量参与
  * 相对强度：大盘下跌日更抗跌，RS 线接近新高
  * 产业组 / 主题：同一细分行业多只股票一起走强才可靠
  * 大周期支撑：周线 20 周线（以日线 100 日均线近似）

流程：
  1. TradingView 选股器：市值 ≥30 亿、股价 ≥10、成交量 ≥50 万、股价 ≥ SMA200、SMA50 ≥ SMA200（第二阶段）
  2. 逐只下载一年日线（Yahoo Finance）并计算：20 日平均成交额（≥1 亿美元）、RS、动能事件、META 回调、VCP
  3. VCP 突破：沿用 8 项评分，并要求 1 个月 / 6 个月涨幅约为标普两倍
  4. META 回调：近 30 个交易日内有动能事件，回调 2%–15%，按 8 项优势计数
  5. 标出未来 14 天内有业绩的股票（课程：业绩前不建大仓）
  6. Stage 名单：Stage 1 → 2 转换候选（200 天线走平、底部整理后接近或刚突破），以及已确认的 Stage 2 名单

用法：python jlaw_daily_screen.py [输出目录]
输出：<输出目录>/每日选股/YYYY-MM-DD.html（主要）、.md、.csv、_图表.png
仅供学习，不构成投资建议。
"""
import csv
import datetime as dt
import glob
import json
import os
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import missing_sessions      # noqa: E402

OUT_DIR = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCREEN_DIR = os.path.join(OUT_DIR, "每日选股")
HIST = os.path.join(OUT_DIR, "大盘报告", "大盘历史.csv")
SCAN = "https://scanner.tradingview.com/america/scan"
COLS = ["name", "description", "close", "market_cap_basic", "Value.Traded", "Perf.1M", "Perf.6M", "sector", "industry",
        "earnings_release_next_date", "earnings_release_date", "average_volume_30d_calc", "exchange"]
EXCH = {}                  # 代码 → 交易所（做 TradingView 图表链接用）


def tv_url(sym):
    """TradingView 日线图链接（例如 NASDAQ:AAPL）。"""
    ex = EXCH.get(sym)
    return "https://www.tradingview.com/chart/?symbol=" + (f"{ex}:{sym}" if ex else sym)

MIN_DOLLAR_VOL = 1e8        # 20 日平均成交额（美元）
BIG_DOLLAR_VOL = 1e9        # 机构大量参与
RISK_PER_TRADE = 0.0035     # J Law：单笔风险约账户 0.35%
META_MAX_RISK = 5.0         # META 回调止损上限 %
VCP_MAX_RISK = 8.0          # VCP 止损上限 %
# A0「回测最佳」名单：META 就绪 + RS ≥ 90，收盘跌 8% 卖（再预挂 −12% 保护单），否则拿 60 个交易日。
# 下面的数字来自 20 年回测（回测/meta_trades20_rs.pkl、回测/K线形态/rs_sys20.json，2006-03 至 2026-08），重跑回测后要人工同步。
BEST_RS_MIN = 90
BEST_CLOSE_STOP, BEST_HARD_STOP, BEST_HOLD = 0.08, 0.12, 60
BEST_BT = dict(n=1024, per_year=50, win=38, ex=2.10, ex_hard=2.00, cagr=13.8, spy_cagr=9.0, h1=6.9, h1_spy=5.4, h2=20.1, h2_spy=12.7,
               maxdd=-56, spy_maxdd=-56, rs80_h2_beat=0,
               up_n=827, up_ex=2.61, dn_n=197, dn_ex=-0.02)      # 信号日 SPY 在 200 天线上 / 下
HOT_GROUP_MIN = 3           # 同一细分行业 ≥3 只 = 热门组


STAGE_SHOW = 20             # 名单先显示前 N 只，其余放在展开里
STAGE_MAX = 200             # 网页最多放 N 只
SLOPE_UP = 1.0              # 200 天线近 21 日升幅 ≥ 此值（%）= 向上；-1.5 至此值 = 走平
BASE_DEPTH = 40             # 底部（近 6 个月）最大振幅 %


def http_json(url, body=None):
    data = json.dumps(body).encode() if body else None
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=60))


def scan():
    spy1m, spy6m = http_json(SCAN, {"symbols": {"tickers": ["AMEX:SPY"]}, "columns": ["Perf.1M", "Perf.6M"]})["data"][0]["d"]
    body = {"filter": [
        {"left": "type", "operation": "equal", "right": "stock"},
        {"left": "exchange", "operation": "in_range", "right": ["NYSE", "NASDAQ", "AMEX"]},
        {"left": "market_cap_basic", "operation": "egreater", "right": 3e9},
        {"left": "close", "operation": "egreater", "right": 10},
        {"left": "volume", "operation": "egreater", "right": 5e5},
        {"left": "average_volume_30d_calc", "operation": "egreater", "right": 5e5},
        {"left": "close", "operation": "egreater", "right": "SMA200"},
        {"left": "SMA50", "operation": "egreater", "right": "SMA200"}],
        "columns": COLS, "range": [0, 3000]}
    rows = [dict(zip(COLS, r["d"])) for r in http_json(SCAN, body)["data"]]
    # 先用 30 日均量 × 股价粗筛成交额，再在日线里精算 20 日平均成交额
    rows = [r for r in rows if (r["close"] or 0) * (r["average_volume_30d_calc"] or 0) >= MIN_DOLLAR_VOL * 0.7]
    # Stage 1 → 2 候选的 50 天线可能还在 200 天线下方，所以多扫一批站上 50 天线的股票（只用于 Stage 名单）
    body["filter"] = body["filter"][:-2] + [{"left": "close", "operation": "egreater", "right": "SMA50"}]
    have = {r["name"] for r in rows}
    extra = [dict(zip(COLS, r["d"])) for r in http_json(SCAN, body)["data"]]
    extra = [r for r in extra if r["name"] not in have and (r["close"] or 0) * (r["average_volume_30d_calc"] or 0) >= MIN_DOLLAR_VOL * 0.7]
    return dict(spy1m=spy1m, spy6m=spy6m, min1m=max(2 * spy1m, 5.0), min6m=max(2 * spy6m, 10.0), rows=rows, extra=extra)


def prices(sym):
    """Yahoo 2 年日线。最近 15 天里缺了某个交易日（Yahoo 偶尔整根是空的）就再取，最多 3 次；还是缺就照样回传，main() 会统计并提醒。"""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym.replace('.', '-')}?range=2y&interval=1d"
    out = None
    for k in range(3):
        try:
            d = http_json(url)["chart"]["result"][0]
            q = d["indicators"]["quote"][0]
            out = [dict(d=dt.date.fromtimestamp(t), o=o, h=h, l=l, c=c, v=v) for t, o, h, l, c, v in
                   zip(d["timestamp"], q["open"], q["high"], q["low"], q["close"], q["volume"]) if None not in (o, h, l, c, v)]
            if not missing_sessions([x["d"] for x in out]):
                return out
            time.sleep(2 * (k + 1))
        except Exception:
            pass
    return out


def gap_report(spy, pxs):
    """回传 (SPY 缺的交易日, {缺的日子: 几只股票缺}, 有数据的股票数)。只看最近 15 天。"""
    spy_gap = missing_sessions([x["d"] for x in spy]) if spy else []
    cnt, n = {}, 0
    for p in pxs:
        if not p:
            continue
        n += 1
        for d in missing_sessions([x["d"] for x in p]):
            cnt[d] = cnt.get(d, 0) + 1
    return spy_gap, cnt, n


def sma(vals, n, back=0):
    end = len(vals) - back
    return sum(vals[end - n:end]) / n if end >= n else None


def ema(vals, n):
    k, e = 2 / (n + 1), vals[0]
    for x in vals[1:]:
        e = x * k + e * (1 - k)
    return e


def analyse(meta, px, spy):
    if not px or len(px) < 210:
        return None
    c = [x["c"] for x in px]; o = [x["o"] for x in px]; h = [x["h"] for x in px]
    l = [x["l"] for x in px]; v = [x["v"] for x in px]
    close, n = c[-1], len(px)
    s10, s20, s50, s100, s200, e20 = sma(c, 10), sma(c, 20), sma(c, 50), sma(c, 100), sma(c, 200), ema(c[-120:], 20)
    dollar20 = sum(c[i] * v[i] for i in range(n - 20, n)) / 20
    if dollar20 < MIN_DOLLAR_VOL:
        return None
    mcap = meta["market_cap_basic"] or 0

    # ---- 相对强度 ----
    spy_c = {x["d"]: x["c"] for x in spy}
    rs = [c[i] / spy_c[px[i]["d"]] for i in range(n) if px[i]["d"] in spy_c]
    rs_near_high = len(rs) > 126 and rs[-1] >= 0.95 * max(rs[-126:])
    down = []                       # 近 20 个交易日中标普下跌的日子：个股 − 标普
    for i in range(n - 20, n):
        d0, d1 = px[i - 1]["d"], px[i]["d"]
        if d0 in spy_c and d1 in spy_c:
            sr = spy_c[d1] / spy_c[d0] - 1
            if sr < 0:
                down.append((c[i] / c[i - 1] - 1) - sr)
    rs_down = sum(down) / len(down) if down else 0
    rs_ok = rs_near_high or (len(down) >= 3 and rs_down > 0)

    # ---- 动能事件（近 30 个交易日，排除今天）----
    thr = 0.05 if mcap >= 2e11 else 0.08
    mom = None
    for i in range(n - 30, n - 1):
        avg50 = sum(v[i - 50:i]) / 50
        ret, gap = c[i] / c[i - 1] - 1, o[i] / c[i - 1] - 1
        vr = v[i] / avg50
        run3 = c[i] / c[i - 3] - 1
        multi = run3 >= 0.12 and all(v[j] > avg50 for j in range(i - 2, i + 1))
        if ((ret >= thr or (gap >= 0.05 and ret >= 0.03)) and vr >= 1.5) or multi:   # 跳空后收跌不算动能
            size = max(ret, run3 if multi else ret)
            if not mom or size >= mom["size"]:
                mom = dict(i=i, date=px[i]["d"], size=size, day=ret, is3=bool(multi and run3 > ret), gap=gap, vr=vr, vol=v[i])
    er_last = meta.get("earnings_release_date")
    catalyst = bool(mom and er_last and abs((dt.datetime.fromtimestamp(er_last, dt.timezone.utc).date() - mom["date"]).days) <= 3)

    er = meta.get("earnings_release_next_date")
    days_to_er = (dt.datetime.fromtimestamp(er, dt.timezone.utc).date() - dt.date.today()).days if er else None
    EXCH[meta["name"]] = meta.get("exchange") or ""
    base = dict(sym=meta["name"], name=(meta["description"] or "")[:30], sector=meta["sector"] or "", industry=meta["industry"] or "",
                close=round(close, 2), dollar20=dollar20, rs_near_high=rs_near_high, rs_down=round(rs_down * 100, 2), rs_ok=rs_ok,
                p1m=round(meta["Perf.1M"] or 0, 1), p6m=round(meta["Perf.6M"] or 0, 1), er_days=days_to_er,
                mom=mom, catalyst=catalyst, px=px)

    # ---- META 回调 ----
    meta_res = None
    if mom:
        peak_i = max(range(mom["i"], n), key=lambda k: h[k])
        peak = h[peak_i]
        pb = (close / peak - 1) * 100
        days_pb = n - 1 - peak_i
        breakout = max(h[mom["i"] - 40:mom["i"]])               # 动能前的前浪顶 = 突破位
        pb_vol = sum(v[peak_i + 1:]) / days_pb if days_pb else v[-1]
        avg50_now = sum(v[-50:]) / 50
        mas = [s10, s20, e20]
        ma_dist = min(abs(close / m - 1) for m in mas) * 100
        zone_lo = min(min(mas), breakout) if close <= breakout * 1.06 else min(mas)   # 只有贴近突破位时才把它算进区间
        stop = min(min(l[-3:]), zone_lo) * 0.99
        risk = (close / stop - 1) * 100
        reward = (peak / close - 1) * 100
        edges = {
            "动能事件": True,
            "低量回调": days_pb >= 2 and pb_vol < 0.6 * mom["vol"] and pb_vol < 1.1 * avg50_now,
            "10/20 天线支撑": ma_dist <= 3 and close >= min(mas) * 0.97,
            "突破位支撑": breakout * 0.98 <= close <= breakout * 1.06,
            "RS 抗跌/新高": rs_ok,
            "周线 20 周线支撑": s100 and 0 <= (close / s100 - 1) * 100 <= 6,
            "业绩/催化剂": catalyst,
            "热门产业组": False,               # 稍后按行业统计后补上
        }
        meta_res = dict(peak=round(peak, 2), pb=round(pb, 1), days_pb=days_pb, breakout=round(breakout, 2),
                        ma_dist=round(ma_dist, 1), stop=round(stop, 2), risk=round(risk, 1), reward=round(reward, 1),
                        rr=round(reward / risk, 1) if risk > 0 else 0, edges=edges, in_pullback=-15 <= pb <= -2 and days_pb >= 2 and close > s50)   # META 回调要守在 50 天线之上

    # ---- VCP 突破（原 8 项）----
    hi52 = max(h[-252:])
    vbase = max(h[-40:-2])
    # 突破点固定用「前 40 天（不含最近 2 天）的最高价」。2026-12-24 以前：收盘一超过它就把突破点改成含今天的新高，
    # 结果「刚突破」「已远离」永远不会出现、「高于突破点 5% 不追」从不生效（41 天 14,634 行里 0 行高于突破点）。
    pivot = vbase
    ext = (close / pivot - 1) * 100
    depths = []
    for a, b in ((-60, -40), (-40, -20), (-20, None)):
        hh, ll = max(h[a:b]), min(l[a:b])
        depths.append((hh - ll) / hh * 100)
    tight10 = (max(h[-10:]) - min(l[-10:])) / max(h[-10:]) * 100
    dry = (sum(v[-10:]) / 10) / (sum(v[-50:]) / 50)
    vstop = min(l[-10:]) * 0.995
    vrisk = (pivot / vstop - 1) * 100
    checks = {"趋势": close > s50 > s200 and s200 > sma(c, 200, 21), "近52周高": close >= 0.75 * hi52,
              "波幅收缩": depths[0] > depths[1] > depths[2], "最后收缩<10%": depths[2] < 10, "紧密≤8%": tight10 <= 8,
              "量缩": dry < 0.9, "止损≤8%": vrisk <= VCP_MAX_RISK, "接近突破点": -6 <= ext <= 5}
    status = ("刚突破" if ext > 0 else "等突破") if -6 <= ext <= 5 else ("已远离" if ext > 5 else "离突破点远")
    vcp = dict(pivot=round(pivot, 2), ext=round(ext, 1), stop=round(vstop, 2), risk=round(vrisk, 1), d=[round(x, 1) for x in depths],
               tight10=round(tight10, 1), dry=round(dry, 2), score=sum(checks.values()), status=status,
               fails="、".join(k for k, ok in checks.items() if not ok))
    base.update(meta=meta_res, vcp=vcp)
    return base


def stage_check(meta, px, spy):
    """判断 Stage 2 / Stage 1 → 2 转换，都不是就返回 None。"""
    if not px or len(px) < 252:
        return None
    c = [x["c"] for x in px]; h = [x["h"] for x in px]; l = [x["l"] for x in px]; v = [x["v"] for x in px]
    n, close = len(px), c[-1]
    dollar20 = sum(c[i] * v[i] for i in range(n - 20, n)) / 20
    if dollar20 < MIN_DOLLAR_VOL:
        return None
    s50, s200 = sma(c, 50), sma(c, 200)
    slope200 = (s200 / sma(c, 200, 21) - 1) * 100
    slope50 = (s50 / sma(c, 50, 10) - 1) * 100
    hi52, lo52 = max(h[-252:]), min(l[-252:])
    spy_c = {x["d"]: x["c"] for x in spy}
    rs = [c[i] / spy_c[px[i]["d"]] for i in range(n) if px[i]["d"] in spy_c]
    if len(rs) < 127:
        return None
    rs1m, rs6m = (rs[-1] / rs[-22] - 1) * 100, (rs[-1] / rs[-127] - 1) * 100
    # 50 天线上穿 200 天线后的天数
    days_cross, full = 0, True
    for b in range(0, n - 200):
        if sma(c, 50, b) > sma(c, 200, b):
            days_cross += 1
        else:
            full = False
            break
    er = meta.get("earnings_release_next_date")
    days_to_er = (dt.datetime.fromtimestamp(er, dt.timezone.utc).date() - dt.date.today()).days if er else None
    EXCH[meta["name"]] = meta.get("exchange") or ""
    base = dict(sym=meta["name"], name=(meta["description"] or "")[:30], industry=meta["industry"] or "", close=round(close, 2),
                p1m=round(meta["Perf.1M"] or 0, 1), p6m=round(meta["Perf.6M"] or 0, 1), er_days=days_to_er, rs6m=round(rs6m, 1),
                rs_high=rs[-1] >= 0.97 * max(rs[-126:]), from_hi=round((close / hi52 - 1) * 100, 1), to50=round((close / s50 - 1) * 100, 1),
                slope200=round(slope200, 1), days_cross=days_cross, cross_full=full)

    if close > s50 > s200 and slope200 >= SLOPE_UP and slope50 > 0 and close >= 0.75 * hi52 and close >= 1.25 * lo52:
        phase = "早期" if days_cross <= 60 else "中段" if days_cross <= 180 else "后段"
        return dict(base, kind="S2", phase=phase, extended=base["to50"] > 25)

    # Stage 1 → 2：底部 = 最近 2 周之前的 6 个月
    bhi, blo = max(h[-136:-10]), min(l[-136:-10])
    depth = (bhi - blo) / bhi * 100
    if (-1.5 <= slope200 < SLOPE_UP and depth <= BASE_DEPTH and close >= s50 and close >= 0.97 * s200 and slope50 >= 0
            and rs1m >= 0 and 0.92 * bhi <= close <= 1.10 * bhi):
        avg50 = sum(v[-60:-10]) / 50
        up = [v[i] / avg50 for i in range(n - 10, n) if c[i] > c[i - 1]]
        vx = round(max(up), 1) if up else 0
        edges = [close > bhi, vx >= 1.5, close > s200, s50 >= 0.98 * s200, base["rs_high"]]
        return dict(base, kind="S12", pivot=round(bhi, 2), to_pivot=round((close / bhi - 1) * 100, 1), depth=round(depth), vx=vx,
                    status="刚突破" if close > bhi else "接近突破", score=sum(edges))
    return None


def market_state():
    if not os.path.exists(HIST):
        return None
    with open(HIST, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    return rows[-1] if rows else None


# ---- 多时间框架（2026-11-10 研究，见 回测/mtf/）：日线出信号，之后 5 个交易日内在 2 小时图上找买点 ----
MTF_WAIT = 5                 # 信号后最多等几个交易日
BRK_CLOSE_STOP, BRK_HOLD = 0.15, 60
PENDING = os.path.join(SCREEN_DIR, "pending.json")     # 等 2 小时买点的名单（盘中提醒 tools/intraday_alerts.py 读）
MTF_BT = dict(brk_d0=0.91, brk_2h=1.27, brk_21y=0.62, brk_21y_w=0.75, a0_d0=3.78, a0_2h=4.82, a0_n=254, a0_2h_n=203, brk_n=4182)


def brk_signal(px):
    """放量突破 50 日高：今天收盘突破前 50 天最高价（昨天还没突破）、量 ≥ 20 日均量 2 倍、
    收盘 > 50 天线 > 200 天线且 50 天线向上；另外标出周线升势（上一周：周收盘 > 10 周线 > 40 周线、10 周线向上）。"""
    if not px or len(px) < 260:
        return None
    c = [x["c"] for x in px]; h = [x["h"] for x in px]; v = [x["v"] for x in px]
    hh50, hh50_y = max(h[-51:-1]), max(h[-52:-2])
    avgv = sum(v[-21:-1]) / 20
    m50, m200, m50_10 = sma(c, 50), sma(c, 200), sma(c, 50, 10)
    if not (c[-1] > hh50 and c[-2] <= hh50_y and avgv and v[-1] >= 2 * avgv and c[-1] > m50 > m200 and m50 > m50_10):
        return None
    wk = {}
    for x in px[:-1]:                                    # 不含今天这一周之前的周收盘
        y, w, _ = x["d"].isocalendar()
        wk[(y, w)] = x["c"]
    wc = list(wk.values())[:-1] if px[-1]["d"].isocalendar()[:2] == list(wk)[-1] else list(wk.values())
    wup = len(wc) >= 42 and wc[-1] > sum(wc[-10:]) / 10 > sum(wc[-40:]) / 40 and sum(wc[-10:]) / 10 > sum(wc[-12:-2]) / 10
    return dict(level=round(hh50, 2), vrel=round(v[-1] / avgv, 1), high=round(h[-1], 2), wup=wup)


PRE_NEAR, PRE_SHOW = 0.05, 20      # 即将突破：离 50 日高 ≤5%；网页和提醒只放 RS 最高的 20 只
# 回测（回测/K线形态/prebrk_bt.py 20 年日线、prebrk_60.py 3 年 60 分钟；重跑后人工同步）
PRE_BT = dict(r1=0.71, r1_n=1066, r1_t=1.2, a3_same=0.38, n_same=0.04, iv20=1.45, i20=0.14, fake=-0.73, fail_pct=36, first_hour=721,
              per_day=54, hit_vol=4)


def prebrk_signal(px):
    """即将突破（等放量）：升势（收盘 > 50 天线 > 200 天线、50 天线向上），收盘离 50 日最高价（含今天）0–5% 还没突破，
    波动收窄（近 10 天平均振幅 < 之前 30 天的 80%），成交量萎缩（近 5 天均量 < 50 日均量）。条件和回测 prebrk_bt.py 一样。"""
    if not px or len(px) < 260:
        return None
    c = [x["c"] for x in px]; h = [x["h"] for x in px]; l = [x["l"] for x in px]; v = [x["v"] for x in px]
    m50, m200, m50_10 = sma(c, 50), sma(c, 200), sma(c, 50, 10)
    level = max(h[-50:])
    dist = 1 - c[-1] / level
    if not (c[-1] > m50 > m200 and m50 > m50_10 and 0 < dist <= PRE_NEAR):
        return None
    tr = [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(len(c) - 40, len(c))]
    atr10, atr30p = sum(tr[-10:]) / 10, sum(tr[:30]) / 30
    v5, v50, avgv = sum(v[-5:]) / 5, sum(v[-50:]) / 50, sum(v[-20:]) / 20
    if not (atr10 < 0.8 * atr30p and v5 < v50) or c[-1] < 5:
        return None
    return dict(level=round(level, 2), dist=round(dist * 100, 1), avgv=round(avgv), need=round(2 * avgv), tight=round(atr10 / atr30p * 100),
                dry=round(v5 / v50 * 100))


DEALS_FILE = os.path.join(SCREEN_DIR, "deals.json")   # 被收购的股票（Luk 选股、综合名单也读这份来排除）
DEAL_RX = re.compile(r"\b(to acquire|acquires|acquired|acquisition|buyout|buy-out|take[- ]private|tender offer|to be bought|merger agreement|"
                     r"agrees? to buy|definitive agreement)\b", re.I)
DEALS = {}


def find_deals(metas, pxs):
    """被收购（宣布收购后股价被钉在收购价附近）：近 60 个交易日内有一天涨 ≥ 15%，之后最近 10 天
    最高最低价差 ≤ 3%、平均每天振幅 ≤ 1%（正常股票不会这么平）；或近 30 天新闻标题说这家公司被收购、且之后股价几乎不动。"""
    titles = []
    for f in sorted(glob.glob(os.path.join(OUT_DIR, "新闻", "20??-??-??_*.json")))[-30:]:
        try:
            titles += [s["title"] for s in json.load(open(f, encoding="utf-8")).get("stories", []) if DEAL_RX.search(s["title"])]
        except (OSError, ValueError):
            pass
    out = {}
    for m, px in zip(metas, pxs):
        if not px or len(px) < 70:
            continue
        c = [x["c"] for x in px]; h = [x["h"] for x in px]; l = [x["l"] for x in px]
        n = len(c)
        jumps = [i for i in range(n - 60, n) if c[i] / c[i - 1] - 1 >= 0.15]
        seg = range(n - 10, n)
        rng10 = (max(h[k] for k in seg) - min(l[k] for k in seg)) / c[-1]
        avg = sum((h[k] - l[k]) / c[k] for k in seg) / 10
        name = re.sub(r",?\s+(Inc\.?|Corp\.?|Corporation|Company|Co\.?|Ltd\.?|plc|Holdings?|Group|N\.V\.|S\.A\.).*$", "",
                      m.get("description") or "", flags=re.I).strip()
        news = next((t for t in titles if len(name) >= 4 and re.search(r"\b" + re.escape(name) + r"\b", t, re.I)), None)
        if jumps and jumps[-1] < n - 10 and rng10 <= 0.03 and avg <= 0.01:
            j = jumps[-1]
            out[m["name"]] = dict(reason=f"{px[j]['d']:%m-%d} 跳涨 {(c[j] / c[j - 1] - 1) * 100:.0f}%，之后 10 天只在 {rng10 * 100:.1f}% 内波动（像被收购后钉在收购价）",
                                  news=news)
        elif news and rng10 <= 0.04 and avg <= 0.012:
            out[m["name"]] = dict(reason="新闻说被收购，股价几乎不动", news=news)
    DEALS.clear()
    DEALS.update(out)
    json.dump(dict(date=str(dt.date.today()), deals=out), open(DEALS_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return out


def save_pending(best, brk, spy, pre=()):
    """今天的 A0 和放量突破信号加进「等 2 小时买点」名单；超过 5 个交易日没触发的移除。"""
    try:
        old = json.load(open(PENDING, encoding="utf-8"))
    except (OSError, ValueError):
        old = []
    dates = [x["d"] for x in spy][-(MTF_WAIT + 1):]
    keep_from = str(dates[0]) if dates else "0000"
    new = [dict(sym=r["sym"], ex=EXCH.get(r["sym"], ""), kind="A0", sig=str(r["px"][-1]["d"]), close=r["close"], high=round(r["px"][-1]["h"], 2),
                stop_pct=BEST_CLOSE_STOP, hard_pct=BEST_HARD_STOP, rs=r.get("rs")) for r in best]
    new += [dict(sym=r["sym"], ex=EXCH.get(r["sym"], ""), kind="BRK", sig=str(r["px"][-1]["d"]), close=r["close"], high=r["brk"]["high"],
                 level=r["brk"]["level"], stop_pct=BRK_CLOSE_STOP, hard_pct=None, wup=r["brk"]["wup"], rs=r.get("rs")) for r in brk]
    # 即将突破：盘中「穿过突破价 + 成交量跑在 2 倍速度上」就提醒（intraday_alerts.py）。
    # 和回测一样：上名单那天的突破价固定，之后等 5 个交易日（2026-12-24 以前每天整份换新，实际只等 1 天）。
    # 所以 PRE 先放旧的：同一只还在等的沿用第一次的突破价和日期。
    pre_new = [dict(sym=r["sym"], ex=EXCH.get(r["sym"], ""), kind="PRE", sig=str(r["px"][-1]["d"]), close=r["close"], level=r["pre"]["level"],
                    avgv=r["pre"]["avgv"], stop_pct=BRK_CLOSE_STOP, hard_pct=None, rs=r.get("rs")) for r in pre]
    pre_old = [x for x in old if x.get("kind") == "PRE"]
    old = [x for x in old if x.get("kind") != "PRE"]
    seen, out = set(), []
    for x in pre_old + new + pre_new + old:              # A0 / 突破：同一只留最新的信号；PRE：留最早的（pre_old 排最前）
        k = (x["sym"], x["kind"])
        if k in seen or x["sig"] <= keep_from:
            continue
        seen.add(k)
        out.append(x)
    json.dump(sorted(out, key=lambda x: (x["kind"], x["sym"])), open(PENDING, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return out


def best_exit_date(today, hold=BEST_HOLD):
    """A0 名单最迟卖出日（约）：明天开盘买，买入那天算第 1 天，第 hold 个交易日收盘卖。只跳过周末，美股假期会让它再晚几天。"""
    d, n = today, 0
    while n < hold:
        d += dt.timedelta(days=1)
        if d.weekday() < 5:
            n += 1
    return f"{d:%Y-%m-%d}"


def shares_per_100k(entry, stop):
    return int(100000 * RISK_PER_TRADE / (entry - stop)) if entry > stop else 0


def charts(items, path):
    """items: [(股票结果, 'META' 或 'VCP')]"""
    try:
        import matplotlib
        matplotlib.use("Agg")
        matplotlib.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "Noto Sans SC", "Arial Unicode MS", "DejaVu Sans"]
        import matplotlib.pyplot as plt
    except ImportError:
        return False
    if not items:
        return False
    cols = 3
    rws = (len(items) + cols - 1) // cols
    fig, axes = plt.subplots(rws, cols, figsize=(18, 4.6 * rws), squeeze=False)
    for ax in axes.flat:
        ax.axis("off")
    for ax, (it, kind) in zip(axes.flat, items):
        ax.axis("on")
        px = it["px"]
        c = [x["c"] for x in px]
        ma = {k: [sum(c[i - k + 1:i + 1]) / k if i >= k - 1 else None for i in range(len(c))] for k in (10, 20, 50, 200)}
        d = px[-130:]
        off = len(px) - len(d)
        for i, x in enumerate(d):
            col = "#26a69a" if x["c"] >= x["o"] else "#ef5350"
            ax.vlines(i, x["l"], x["h"], color=col, lw=0.7)
            ax.vlines(i, min(x["o"], x["c"]), max(x["o"], x["c"]), color=col, lw=3)
        for k, colr in ((10, "#9e9e9e"), (20, "#43a047"), (50, "#1e88e5"), (200, "#e53935")):
            ax.plot(range(len(d)), ma[k][off:], color=colr, lw=1)
        er = f" | 业绩 {it['er_days']} 天后" if it["er_days"] is not None and 0 <= it["er_days"] <= 14 else ""
        if kind == "META":
            m = it["meta"]
            ax.axhline(m["breakout"], color="#ff9800", ls="--", lw=1.2)
            ax.axhline(m["stop"], color="#8e24aa", ls=":", lw=1.2)
            mi = it["mom"]["i"] - off
            if 0 <= mi < len(d):
                ax.annotate("动能", (mi, d[mi]["l"]), xytext=(mi, d[mi]["l"] * 0.95), color="#2E7D32", fontsize=9,
                            ha="center", arrowprops=dict(arrowstyle="->", color="#2E7D32"))
            n_e = sum(m["edges"].values())
            title = f"[META 回调] {it['sym']} {it['name'][:18]}\n优势 {n_e}/8 | 回调 {m['pb']}% | 止损 {m['risk']}% | 到前高 {m['rr']}R{er}"
        else:
            v = it["vcp"]
            ax.axhline(v["pivot"], color="#ff9800", ls="--", lw=1.2)
            ax.axhline(v["stop"], color="#8e24aa", ls=":", lw=1.2)
            title = f"[VCP 突破] {it['sym']} {it['name'][:18]}\n得分 {v['score']}/8 | 距突破点 {v['ext']}% | 止损 {v['risk']}%{er}"
        ax.set_title(title, fontsize=10, loc="left")
        ax.tick_params(labelsize=8, labelbottom=False)
        ax.grid(alpha=0.2)
    fig.tight_layout()
    fig.savefig(path, dpi=75)
    return True


def fmt_money(x):
    return f"{x / 1e9:.1f}B" if x >= 1e9 else f"{x / 1e6:.0f}M"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    os.makedirs(SCREEN_DIR, exist_ok=True)
    today = dt.date.today()
    s = scan()
    spy = prices("SPY")
    with ThreadPoolExecutor(8) as ex:
        pxs = list(ex.map(lambda r: prices(r["name"]), s["rows"]))
    # ---- 日线缺一天的检查（2026-12-23：Yahoo 整个市场缺 12-22，名单少了 2 只、止损价也偏了，页面没有提醒）----
    # SPY 缺、或 ≥5% 的股票缺同一天 → 等一下整份重取（GAP_WAIT_TRIES 次，每次 GAP_WAIT_SEC 秒）；还是缺 → 严重问题（--strict 时网站保留上一份）
    gap_waited = 0
    for k in range(int(os.environ.get("GAP_WAIT_TRIES", "3")) + 1):
        spy_gap, gap_cnt, n_px = gap_report(spy, pxs)
        wide = sorted(d for d, c in gap_cnt.items() if c >= max(3, 0.05 * n_px))
        if not spy_gap and not wide:
            break
        if k == int(os.environ.get("GAP_WAIT_TRIES", "3")):
            break
        wait = int(os.environ.get("GAP_WAIT_SEC", "300"))
        print(f"日线缺 {', '.join(str(d) for d in sorted(set(spy_gap) | set(wide)))}，等 {wait} 秒再取", file=sys.stderr, flush=True)
        time.sleep(wait)
        gap_waited += wait
        spy = prices("SPY")
        with ThreadPoolExecutor(8) as ex:
            pxs = list(ex.map(lambda r: prices(r["name"]), s["rows"]))
    gap_days = sorted(set(spy_gap) | set(wide))
    few = sum(c for d, c in gap_cnt.items() if d not in wide)
    gap_checks = [dict(name="日线有没有缺一天", ok=not gap_days, critical=bool(gap_days),
                       detail=(f"Yahoo 日线缺 {'、'.join(str(d) for d in gap_days)}（SPY {'缺' if spy_gap else '有'}；"
                               f"{max((gap_cnt.get(d, 0) for d in gap_days), default=0)}/{n_px} 只股票缺），等了 {gap_waited // 60} 分钟还是没有。"
                               "均线、止损价、名单都会算错，所以这次不更新网站" if gap_days else
                               f"SPY 和 {n_px} 只股票最近 15 天的交易日都齐全" + (f"（另有 {few} 只个别缺一天，多半是停牌）" if few else "")))]
    res = [x for x in (analyse(m, p, spy) for m, p in zip(s["rows"], pxs)) if x]
    with ThreadPoolExecutor(8) as ex:
        px_extra = list(ex.map(lambda r: prices(r["name"]), s["extra"]))
    # ---- 排除被收购的股票（宣布收购后跳涨、之后股价被钉在收购价附近，不是真的强势）----
    deals = find_deals(s["rows"] + s["extra"], pxs + px_extra)
    res = [r for r in res if r["sym"] not in deals]
    staged = [x for x in (stage_check(m, p, spy) for m, p in zip(s["rows"] + s["extra"], pxs + px_extra)) if x]
    staged = [x for x in staged if x["sym"] not in deals]
    stage2 = sorted([x for x in staged if x["kind"] == "S2"], key=lambda x: -x["rs6m"])
    stage12 = sorted([x for x in staged if x["kind"] == "S12"], key=lambda x: (-x["score"], abs(x["to_pivot"])))

    # ---- 产业组：有动能事件或通过 VCP 相对强度层的股票，按细分行业计数 ----
    rs_layer = {r["sym"] for r in res if r["p1m"] >= s["min1m"] and r["p6m"] >= s["min6m"]}
    groups = {}
    for r in res:
        if r["mom"] or r["sym"] in rs_layer:
            groups.setdefault(r["industry"], []).append(r["sym"])
    hot = {k: v for k, v in groups.items() if k and len(v) >= HOT_GROUP_MIN}
    for r in res:
        if r["meta"]:
            r["meta"]["edges"]["热门产业组"] = r["industry"] in hot
            r["meta"]["n_edges"] = sum(r["meta"]["edges"].values())

    soon = lambda r: r["er_days"] is not None and 0 <= r["er_days"] <= 14
    meta_all = [r for r in res if r["meta"] and r["meta"]["in_pullback"]]
    meta_ready = [r for r in meta_all if r["meta"]["edges"]["低量回调"]
                  and (r["meta"]["edges"]["10/20 天线支撑"] or r["meta"]["edges"]["突破位支撑"])
                  and r["meta"]["risk"] <= META_MAX_RISK and r["meta"]["n_edges"] >= 4]
    meta_watch = [r for r in meta_all if r not in meta_ready and r["meta"]["n_edges"] >= 3 and r["meta"]["risk"] <= VCP_MAX_RISK]
    meta_ready.sort(key=lambda r: (-r["meta"]["n_edges"], r["meta"]["risk"]))
    # ---- A0. 回测最佳：META 就绪 + RS Rating ≥ 90（20 年回测，见 回测/K线形态/README.md 和 CLAUDE.md 第 6 节）----
    from rs_rating import load as rs_load
    rs_now = rs_load()
    for r in res:
        r["rs"] = ((rs_now.get("stocks") or {}).get(r["sym"]) or {}).get("rating") if rs_now else None
    # 20 年回测没有「业绩/催化剂」这一项（回测/backtest.py 没有历史财报日），所以 A0 数优势时不算它，名单才和回测数字对得上（2026-12-24）
    for r in meta_ready:
        r["meta"]["n_bt"] = r["meta"]["n_edges"] - bool(r["meta"]["edges"]["业绩/催化剂"])
    best = sorted([r for r in meta_ready if (r["rs"] or 0) >= BEST_RS_MIN and r["meta"]["n_bt"] >= 4], key=lambda r: (-r["rs"], -r["meta"]["n_edges"]))
    best_dropped = [r["sym"] for r in meta_ready if (r["rs"] or 0) >= BEST_RS_MIN and r["meta"]["n_bt"] < 4]
    spy_c = [x["c"] for x in spy] if spy else []
    spy200 = (spy_c[-1], sma(spy_c, 200)) if len(spy_c) >= 200 else None     # 回测里 SPY 在 200 天线下面时这个系统不赚
    # ---- 放量突破 50 日高（多时间框架研究里最适合「2 小时买点」的系统）：SPY 要在 200 天线上 ----
    brk = []
    if spy200 and spy200[0] > spy200[1]:
        for r in res:
            b_ = brk_signal(r["px"])
            if b_:
                r["brk"] = b_
                brk.append(r)
        brk.sort(key=lambda r: (not r["brk"]["wup"], -(r.get("rs") or 0)))
    # ---- 即将突破（等放量）：还没突破、离 50 日高 ≤5%、收窄 + 缩量；SPY 在 200 天线上才列；按 RS 取前 PRE_SHOW 只 ----
    pre, pre_total = [], 0
    if spy200 and spy200[0] > spy200[1]:
        got = set(r["sym"] for r in brk)
        for r in res:
            p_ = prebrk_signal(r["px"]) if r["sym"] not in got else None
            if p_:
                r["pre"] = p_
                pre.append(r)
        pre.sort(key=lambda r: (-(r.get("rs") or 0), r["pre"]["dist"]))
        pre_total = len(pre)
        pre = pre[:PRE_SHOW]
    pending = save_pending(best if spy200 and spy200[0] > spy200[1] else [], brk, spy, pre)   # SPY 跌破 200 天线时 A0 不开新仓
    meta_watch.sort(key=lambda r: (-r["meta"]["n_edges"], r["meta"]["risk"]))
    vcp_pool = [r for r in res if r["sym"] in rs_layer]
    vcp_ready = [r for r in vcp_pool if r["vcp"]["score"] >= 6 and r["vcp"]["status"] in ("等突破", "刚突破") and r["vcp"]["risk"] <= VCP_MAX_RISK]
    vcp_watch = [r for r in vcp_pool if r not in vcp_ready and r["vcp"]["score"] >= 5 and r["vcp"]["status"] in ("等突破", "刚突破")]
    vcp_ready.sort(key=lambda r: (-r["vcp"]["score"], r["vcp"]["risk"]))
    vcp_watch.sort(key=lambda r: (-r["vcp"]["score"], r["vcp"]["risk"]))
    fresh_mom = sorted([r for r in res if r["mom"] and (len(r["px"]) - 1 - r["mom"]["i"]) <= 5],
                       key=lambda r: -r["mom"]["size"])

    # ---- 全部名单按 RS Rating 由高到低排（没有 RS 的放最后）----
    for x in staged:
        x["rs"] = ((rs_now.get("stocks") or {}).get(x["sym"]) or {}).get("rating") if rs_now else None
    by_rs = lambda r: -(r.get("rs") or 0)
    for lst in (meta_ready, meta_watch, vcp_ready, vcp_watch, best, brk, stage12, stage2, fresh_mom):
        lst.sort(key=by_rs)

    # ---- 与上一份比较 ----
    prev_files = sorted(f for f in os.listdir(SCREEN_DIR) if f.endswith(".csv") and f[:10] != str(today))
    prev_set = set()
    if prev_files:
        with open(os.path.join(SCREEN_DIR, prev_files[-1]), encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                if row.get("就绪") in ("META", "VCP") or int(row.get("得分(8)") or 0) >= 6:
                    prev_set.add(row["代码"])
    ready_syms = [r["sym"] for r in meta_ready + vcp_ready]
    new_names = [x for x in dict.fromkeys(ready_syms) if x not in prev_set] if prev_files else []

    ms = market_state()
    state = ms["state"] if ms else "（未知：还没有大盘报告）"

    # ---- Markdown ----
    def er_txt(r):
        return f"⚠ {r['er_days']} 天后" if soon(r) else ("—" if r["er_days"] is None else f"{r['er_days']} 天后")

    def meta_md(rows):
        out = ["| 股票 | 行业 | 收盘 | 动能日 | 回调 | 突破位 | 建议止损 | 止损 | 到前高 | 优势 | 每10万股数 | 业绩 | 优势明细 |",
               "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in rows:
            m, mo = r["meta"], r["mom"]
            ok = "、".join(k for k, b in m["edges"].items() if b)
            out.append(f"| {r['sym']} | {r['industry'][:18]} | {r['close']} | {mo['date']:%m-%d} +{mo['size']*100:.0f}%（量 {mo['vr']:.1f}x） | "
                       f"{m['pb']}% | {m['breakout']} | {m['stop']} | {m['risk']}% | {m['rr']}R | {m['n_edges']}/8 | "
                       f"{shares_per_100k(r['close'], m['stop'])} | {er_txt(r)} | {ok} |")
        return out

    def vcp_md(rows):
        out = ["| 股票 | 行业 | 收盘 | 突破点 | 距突破点 | 建议止损 | 止损 | 得分 | 状态 | 每10万股数 | 业绩 | 未通过项 |",
               "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in rows:
            v = r["vcp"]
            out.append(f"| {r['sym']} | {r['industry'][:18]} | {r['close']} | {v['pivot']} | {v['ext']}% | {v['stop']} | {v['risk']}% | "
                       f"{v['score']}/8 | {v['status']} | {shares_per_100k(v['pivot'], v['stop'])} | {er_txt(r)} | {v['fails'] or '—'} |")
        return out

    lines = [f"# J Law 每日选股 {today}", "",
             f"**大盘状态**：{state}" + (f"（大盘报告日期 {ms['date']}）" if ms else ""),
             f"**股票池**：第二阶段 + 日均成交额 ≥ 1 亿美元 **{len(res)} 只**；动能事件 {sum(1 for r in res if r['mom'])} 只；"
             f"VCP 相对强度层 {len(vcp_pool)} 只（1M ≥{s['min1m']:.1f}%、6M ≥{s['min6m']:.1f}%）", ""]
    if "血汗钱" in state:
        lines += ["> 🔴 血汗钱：以现金为主、冬眠。名单只作观察，留意谁在逆市走强。", ""]
    elif "警戒" in state:
        lines += ["> 🟡 警戒：只做优势最多、止损最窄的形态，单笔风险减半。", ""]
    lines += [f"## A0. 回测最佳：META 就绪 + RS Rating ≥ {BEST_RS_MIN}：{len(best)} 只", ""]
    if not rs_now:
        lines += ["今天没有 RS Rating 数据，这个名单无法计算。"]
    elif best:
        lines += ["| 股票 | RS | 收盘 | 收盘跌破就卖（≈收盘 −8%） | 预挂保护单（≈收盘 −12%） | 最迟卖出（约） | 业绩 |", "|---|---|---|---|---|---|---|"]
        lines += [f"| {r['sym']} | {r['rs']} | {r['close']} | {r['close'] * (1 - BEST_CLOSE_STOP):.2f} | {r['close'] * (1 - BEST_HARD_STOP):.2f} | "
                  f"{best_exit_date(today)} | {er_txt(r)} |" for r in best]
    else:
        lines += ["今天没有符合条件的股票（META 就绪里没有 RS ≥ 90 的）。"]
    lines += ["", f"做法：5 个交易日内等 2 小时K线收盘重新站上 2 小时 20 EMA 才买（Telegram 盘中提醒；不方便看盘就明天开盘买）；以后收盘比买价跌 8% 就第二天开盘卖，同时预挂买价 −12% 的止损单防大跌；没卖的话拿 {BEST_HOLD} 个交易日后卖。"
              f"20 年回测 {BEST_BT['n']:,} 笔，平均每笔比同期买 SPY 多赚 {BEST_BT['ex']:+.2f}%（每 $1 万约 ${BEST_BT['ex'] * 100:.0f}），胜率约 {BEST_BT['win']}%。"
              + (f"今天 SPY {'在' if spy200[0] > spy200[1] else '跌破'} 200 天线{'上面' if spy200[0] > spy200[1] else '（回测里这时没有优势：不开新仓，已买的照规则卖）'}。" if spy200 else ""), ""]
    lines += ["", f"## A3. 放量突破 50 日高 · 等 2 小时买点：{len(brk)} 只", "",
              "信号后 5 个交易日内，第一根 2 小时K线（09:30–11:30）的高点被之后的 2 小时收盘突破就买；收盘跌 15% 卖，否则拿 60 天。", ""]
    lines += [f"- {r['sym']}（{r['industry'][:18]}）收盘 {r['close']}，突破 50 日高 {r['brk']['level']}，量 {r['brk']['vrel']}x"
              + ("，周线升势" if r["brk"]["wup"] else "") for r in brk] or ["今天没有。"]
    lines += ["", f"## A4. 即将突破 · 等放量：{len(pre)} 只（符合条件 {pre_total} 只，按 RS 取前 {PRE_SHOW}）", "",
              "还没突破。盘中价格穿过突破价、而且成交量跑在平常 2 倍速度上才买（Telegram 盘中提醒）；收盘跌 15% 卖，否则拿 60 天。", ""]
    lines += [f"- {r['sym']}（{r['industry'][:18]}）RS {r.get('rs') or '—'}，收盘 {r['close']}，突破价 {r['pre']['level']}（还差 {r['pre']['dist']}%），"
              f"当天要有约 {r['pre']['need'] / 1e6:.1f}M 股" for r in pre] or ["今天没有。"]
    lines += ["", f"## A1. META 回调就绪（动能后低量回调到均线/突破位，止损 ≤5%，优势 ≥4）：{len(meta_ready)} 只", ""]
    lines += meta_md(meta_ready[:15]) if meta_ready else ["今天没有符合条件的股票。"]
    lines += ["", f"## A2. VCP 突破就绪（得分 ≥6、接近突破点、止损 ≤8%）：{len(vcp_ready)} 只", ""]
    lines += vcp_md(vcp_ready[:15]) if vcp_ready else ["今天没有符合条件的股票。"]
    lines += ["", f"## B. 观察名单：META {len(meta_watch)} 只、VCP {len(vcp_watch)} 只", ""]
    lines += meta_md(meta_watch[:10]) if meta_watch else []
    lines += [""] + (vcp_md(vcp_watch[:10]) if vcp_watch else [])
    lines += ["", f"## 热门产业组（同一行业 ≥{HOT_GROUP_MIN} 只出现动能或强势）", ""]
    lines += [f"- **{k}**（{len(v)}）：{'、'.join(v[:12])}" for k, v in sorted(hot.items(), key=lambda x: -len(x[1]))[:10]] or ["无。"]
    lines += ["", "## 近 5 日新的动能事件（等它低量回调到 META 区间）", ""]
    lines += [f"- {r['sym']}（{r['industry'][:20]}）{r['mom']['date']:%m-%d} +{r['mom']['size']*100:.0f}%，量 {r['mom']['vr']:.1f}x"
              + ("，业绩催化" if r["catalyst"] else "") for r in fresh_mom[:15]] or ["无。"]
    if new_names:
        lines += ["", "**新进入就绪名单**（对比上一份）：" + "、".join(new_names[:20])]
    lines += ["", f"## C1. Stage 1 → 2 转换候选：{len(stage12)} 只（前 {STAGE_SHOW} 只）", "",
              "| 股票 | 行业 | 收盘 | 底部高点 | 距高点 | 状态 | 量比 | 得分 | 业绩 |", "|---|---|---|---|---|---|---|---|---|"]
    lines += [f"| {r['sym']} | {r['industry'][:18]} | {r['close']} | {r['pivot']} | {r['to_pivot']}% | {r['status']} | {r['vx']}x | {r['score']}/5 | {er_txt(r)} |"
              for r in stage12[:STAGE_SHOW]]
    lines += ["", f"## C2. Stage 2 名单：{len(stage2)} 只（按 6 个月 RS 排序，前 {STAGE_SHOW} 只）", "",
              "| 股票 | 行业 | 收盘 | 1月 | 6月 | RS 6月 | 距52周高 | 距50天线 | 阶段 | 业绩 |", "|---|---|---|---|---|---|---|---|---|---|"]
    lines += [f"| {r['sym']} | {r['industry'][:18]} | {r['close']} | {r['p1m']}% | {r['p6m']}% | {r['rs6m']}% | {r['from_hi']}% | {r['to50']}% | {r['phase']} | {er_txt(r)} |"
              for r in stage2[:STAGE_SHOW]]
    lines += ["", "## 下单前仍须人工确认",
              "- META 回调：确认动能有催化剂（业绩、指引、新产品、主题），回调成交量明显萎缩，股价守在 10/20 天线或突破位区间",
              "- VCP 突破：最后收缩 < 10%，带量突破才买，高于突破点 5% 不追",
              f"- 止损 3–5%（META）/ ≤8%（VCP），目标 ≥ 3–5R；单笔风险约账户 {RISK_PER_TRADE*100:.2f}%（表中「每10万股数」按此计算）",
              "- 同组其他股票也强才可靠；⚠ 14 天内有业绩不建大仓；大盘不利时降低仓位",
              "", "优势定义：动能事件 = 近 30 日内单日 ≥8%（市值 ≥2,000 亿为 5%）或跳空 ≥5% 且量 ≥1.5 倍，或 3 日 ≥12% 且连续放量；"
              "低量回调 = 回调期均量 < 动能日量 60% 且 ≤ 50 日均量 1.1 倍；均线支撑 = 距 10/20 SMA 或 20 EMA ≤3%；"
              "突破位 = 动能前 40 日最高点；周线 20 周线以 100 日均线近似。跳空那一种当天还要收涨 ≥3%；META 回调 = 从高点回落 2–15%、至少 2 天、收盘在 50 天线上。"
              "股票池另外要求成交量和 30 日均量 ≥ 50 万股。VCP 突破点 = 前 40 天（不含最近 2 天）最高价，固定不动；收盘高于它 0–5% = 刚突破，>5% = 已远离（不追）。程序化近似，仅供学习，不构成投资建议。"]
    md = os.path.join(SCREEN_DIR, f"{today}.md")
    with open(md, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    # ---- CSV ----
    with open(os.path.join(SCREEN_DIR, f"{today}.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["代码", "名称", "板块", "行业", "收盘价", "日均成交额(百万)", "RS近新高", "跌日超额%", "1个月%", "6个月%",
                    "动能日", "动能幅度%", "动能量比", "业绩催化", "META回调%", "突破位", "META止损", "META止损%", "META到前高R", "META优势",
                    "VCP突破点", "VCP距突破点%", "VCP止损", "VCP止损%", "得分(8)", "VCP状态", "业绩天数", "就绪"])
        for r in sorted(res, key=lambda r: r["sym"]):
            m, mo, v = r["meta"] or {}, r["mom"] or {}, r["vcp"]
            ready = "META" if r in meta_ready else ("VCP" if r in vcp_ready else "")
            w.writerow([r["sym"], r["name"], r["sector"], r["industry"], r["close"], round(r["dollar20"] / 1e6), r["rs_near_high"],
                        r["rs_down"], r["p1m"], r["p6m"], mo.get("date", ""), round(mo["size"] * 100, 1) if mo else "",
                        round(mo["vr"], 1) if mo else "", r["catalyst"], m.get("pb", ""), m.get("breakout", ""), m.get("stop", ""),
                        m.get("risk", ""), m.get("rr", ""), m.get("n_edges", ""), v["pivot"], v["ext"], v["stop"], v["risk"],
                        v["score"], v["status"], r["er_days"], ready])

    chart_items = [(r, "META") for r in meta_ready[:6]] + [(r, "VCP") for r in vcp_ready[:3]]
    chart_items += [(r, "META") for r in meta_watch] + [(r, "VCP") for r in vcp_watch]
    png = os.path.join(SCREEN_DIR, f"{today}_图表.png")
    has_png = charts(chart_items[:9], png)
    html_path = os.path.join(SCREEN_DIR, f"{today}.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(build_html(today, state, ms, s, len(res), sum(1 for r in res if r["mom"]), len(vcp_pool), meta_ready, vcp_ready,
                           meta_watch, vcp_watch, hot, fresh_mom, new_names, png if has_png else None, stage12, stage2, best, spy200, brk, pre, pre_total, best_dropped))

    print(json.dumps({"html": html_path, "date": str(today), "data_date": str(spy[-1]["d"]) if spy else None,
                      "market_state": state, "universe": len(res),
                      "meta_ready": [(r["sym"], r["meta"]["n_edges"], r["meta"]["risk"], r["er_days"]) for r in meta_ready[:10]],
                      "vcp_ready": [(r["sym"], r["vcp"]["score"], r["vcp"]["risk"], r["er_days"]) for r in vcp_ready[:10]],
                      "best": [(r["sym"], r["rs"], r["close"], r["er_days"]) for r in best],
                      "brk": [(r["sym"], r["brk"]["wup"]) for r in brk], "pending": len(pending),
                      "watch": [r["sym"] for r in (meta_watch + vcp_watch)[:12]],
                      "hot_groups": {k: len(v) for k, v in sorted(hot.items(), key=lambda x: -len(x[1]))[:6]},
                      "fresh_momentum": [r["sym"] for r in fresh_mom[:10]], "new_ready": new_names[:10],
                      "stage12": len(stage12), "stage2": len(stage2), "stage12_top": [r["sym"] for r in stage12[:15]],
                      "report": md, "chart": png if has_png else None, "checks": gap_checks}, ensure_ascii=False))


def build_html(today, state, ms, s, n_univ, n_mom, n_vcp, meta_ready, vcp_ready, meta_watch, vcp_watch, hot, fresh_mom, new_names, png_path, stage12=(), stage2=(), best=(), spy200=None, brk=(), pre=(), pre_total=0, best_dropped=()):
    """单文件 HTML（内联样式，图表以 base64 内嵌）。"""
    import base64
    import html as h
    from rs_rating import load as rs_load, badge as rs_badge, top_table as rs_top, stale_note as rs_stale
    rs = rs_load()
    key = state[0] if state and state[0] in "🔴🟡🟢" else None
    col = {"🔴": ("#C62828", "#FDECEA"), "🟡": ("#B26A00", "#FFF4E0"), "🟢": ("#2E7D32", "#E8F5E9")}.get(key, ("#555", "#f0f0f0"))
    advice = {"🔴": "以现金为主、冬眠：名单只作观察，留意谁在逆市走强，不建议新开大仓。",
              "🟡": "警戒：只做优势最多、止损最窄的形态，单笔风险减半。",
              "🟢": "躺赚：动能后低量回调到 META 区间、或 VCP 带量突破时买入领导股。"}.get(key, "先确认大盘状态再操作。")
    td = 'style="padding:6px 8px;border-bottom:1px solid #eee;white-space:nowrap;"'
    tdw = 'style="padding:6px 8px;border-bottom:1px solid #eee;color:#666;font-size:12px;"'
    th = 'style="padding:6px 8px;background:#f5f5f5;text-align:left;font-weight:600;border-bottom:1px solid #ddd;white-space:nowrap;"'

    def er(r):
        if r["er_days"] is not None and 0 <= r["er_days"] <= 14:
            return f'<span style="color:#C62828;font-weight:600;">⚠ {r["er_days"]} 天后</span>'
        return "—" if r["er_days"] is None else f'{r["er_days"]} 天后'

    def link(sym):
        return (f'<a href="{h.escape(tv_url(sym))}" target="_blank" rel="noopener" title="在 TradingView 打开 {h.escape(sym)} 的图表" '
                f'style="color:#1565C0;text-decoration:none;font-weight:700;">{h.escape(sym)} <span style="font-size:11px;">📈</span></a>')

    def name(r):
        return f'{link(r["sym"])}{rs_badge(rs, r["sym"])}<br><span style="color:#888;font-size:11px;">{h.escape(r["name"][:22])}</span>'

    def wrap(head, body):
        hd = "".join(f"<th {th}>{x}</th>" for x in head)
        return f'<div style="overflow-x:auto;"><table style="width:100%;border-collapse:collapse;font-size:13px;"><tr>{hd}</tr>{body}</table></div>'

    def fold(title, body, color="#1565C0"):
        """每天都一样的规则 / 说明、或次要名单：收起来，点一下才展开，让当天的数据排在前面。"""
        return (f'<details class="fold" style="margin:0 0 8px;"><summary style="cursor:pointer;color:{color};font-size:13px;font-weight:600;padding:4px 0;">'
                f'{title}</summary><div style="margin-top:6px;">{body}</div></details>')

    def meta_tbl(rows):
        if not rows:
            return '<p style="color:#777;">今天没有符合条件的股票。</p>'
        body = ""
        for r in rows:
            m, mo = r["meta"], r["mom"]
            ok = "、".join(k for k, b in m["edges"].items() if b)
            rc = "#2E7D32" if m["risk"] <= META_MAX_RISK else "#C62828"
            body += (f'<tr><td {td}>{name(r)}</td><td {td}>{h.escape(r["industry"][:20])}</td><td {td}>{r["close"]}</td>'
                     f'<td {td}>{mo["date"]:%m-%d} <b style="color:#2E7D32;">{"3 日 " if mo.get("is3") else ""}+{mo["size"]*100:.0f}%</b><br><span style="color:#888;font-size:11px;">量 {mo["vr"]:.1f}x{"，业绩" if r["catalyst"] else ""}</span></td>'
                     f'<td {td}>{m["pb"]}%</td><td {td}><b>{m["breakout"]}</b></td><td {td}>{m["stop"]}</td>'
                     f'<td {td}><span style="color:{rc};">{m["risk"]}%</span></td><td {td}>{m["rr"]}R</td>'
                     f'<td {td}><b>{m["n_edges"]}/8</b></td><td {td}>{shares_per_100k(r["close"], m["stop"])}</td><td {td}>{er(r)}</td>'
                     f'<td {tdw}>{h.escape(ok)}</td></tr>')
        return wrap(("股票", "行业", "收盘", "动能日", "回调", "突破位", "建议止损", "止损", "到前高", "优势", "每10万股数", "业绩", "优势明细"), body)

    def best_tbl(rows):
        if not rs:
            return '<p style="color:#C62828;">今天没有 RS Rating 数据，这个名单无法计算。</p>'
        if not rows:
            return f'<p style="color:#777;">今天没有符合条件的股票（META 就绪名单里没有 RS ≥ {BEST_RS_MIN} 的）。没有就不买，不要放宽到 RS 80。</p>'
        body = ""
        for r in rows:
            c = r["close"]
            body += (f'<tr><td {td}>{name(r)}</td><td {td}>{h.escape(r["industry"][:20])}</td><td {td}><b>{c}</b></td>'
                     f'<td {td}><b style="color:#C62828;">{c * (1 - BEST_CLOSE_STOP):.2f}</b></td><td {td}>{c * (1 - BEST_HARD_STOP):.2f}</td>'
                     f'<td {td}>{best_exit_date(today)}</td><td {td}>{er(r)}</td>'
                     f'<td {tdw}>回测算的优势 {r["meta"]["n_bt"]}/7（J Law 8 项里 {r["meta"]["n_edges"]} 项），J Law 原止损 {r["meta"]["stop"]}（{r["meta"]["risk"]}%）</td></tr>')
        return wrap(("股票", "行业", "今天收盘", "收盘跌破就卖<br>（≈收盘 −8%）", "预挂保护单<br>（≈收盘 −12%）", "最迟卖出（约）", "业绩", "参考"), body)

    b = BEST_BT
    if spy200:
        up = spy200[0] > spy200[1]
        spy_line = (f'<div style="margin:0 0 8px;padding:8px 12px;border-left:4px solid {"#2E7D32" if up else "#C62828"};background:{"#E8F5E9" if up else "#FDECEA"};font-size:13px;line-height:1.6;">'
                    f'<b>今天 SPY {spy200[0]:.2f}，{"在" if up else "跌破"} 200 天线（{spy200[1]:.2f}）{"上面" if up else ""}。</b>'
                    f'回测里信号那天 SPY 在 200 天线上：{b["up_n"]} 笔，每笔比 SPY 多 {b["up_ex"]:+.2f}%；在 200 天线下：{b["dn_n"]} 笔，{b["dn_ex"]:+.2f}%（等于白做）。'
                    + ("" if up else "<b style=\"color:#C62828;\">现在不开新仓（已买的照规则卖）：账户回测里「SPY 跌破 200 天线就不买」比照买好（没持股的钱放 QQQ：每年 +19.3% vs +15.2%）。</b>") + "</div>")
    else:
        spy_line = ""
    red_line = ('<div style="margin:0 0 8px;padding:8px 12px;border-left:4px solid #C62828;background:#FDECEA;font-size:13px;line-height:1.6;">'
                '<b style="color:#C62828;">今天大盘是红灯（血汗钱）：名单只观察，先不买。</b>最终灯号看页面最上面。</div>') if key == "🔴" else ""
    best_rules = red_line + spy_line + f"""<div style="margin:0 0 8px;padding:10px 14px;background:#F1F8E9;border:1px solid #C5E1A5;border-radius:6px;font-size:13px;line-height:1.7;">
<b>怎么做：</b>
<ol style="margin:4px 0 6px;padding-left:20px;">
<li><b>买（新，推荐）：</b>名单出来后 5 个交易日内，等 <b>2 小时K线收盘重新站上 2 小时 20 EMA</b>（前一根在 20 EMA 下面）才买，收盘价就是你的「买价」；
5 天内一直没出现就不买。Telegram 会在盘中提醒（「盘中买点提醒」）。3 年回测：{MTF_BT['a0_n']} 个信号里有 {MTF_BT['a0_2h_n']} 个等到这个买点，每笔比 SPY 多赚 {MTF_BT['a0_2h']:+.2f}%（{MTF_BT['a0_n']} 个全部次日开盘买是 {MTF_BT['a0_d0']:+.2f}%），
少买约 20%（多数是会亏的），但笔数少、统计上还不算可靠。<a href="img/mtf/a0_lite.png" target="_blank">看图例</a> · <a href="img/mtf/a0_coin.png" target="_blank">没出现就不买的例子</a><br>
<span style="color:#666;">不方便看盘：照旧做法，名单出来的第二天开盘买（开盘价就是买价），20 年回测有效。</span></li>
<li><b>马上挂一张止损单：</b>买价 × 0.88（−12%）。这张单是防大跌的保险，平时不会碰到。</li>
<li><b>每天收盘后看一次：</b>收盘价比买价低 8% 以上 → 第二天开盘卖掉。盘中跌超过 8% 但收盘回到 −8% 以内，不用卖。</li>
<li><b>没被止损的话：</b>拿满 {BEST_HOLD} 个交易日（约 3 个月），第 {BEST_HOLD} 天收盘卖。中途涨很多也不提早卖。</li>
<li><b>买多少：</b>每只约账户的 12.5%（= 每笔最多亏账户 1% ÷ 8%），最多同时 8 只（8 × 12.5% = 100%）；没持股的钱放 QQQ（或 SPY）。</li>
<li><b>SPY 跌破 200 天线时不开新仓</b>（名单照样显示，只看不买）。</li>
<li><b>持有期间有财报：照拿，不用提前卖</b>（回测：财报前一天全卖，账户每年少赚约 3 个百分点，最大回落也没变小）。还没买、几天后有财报也照样可以买。</li></ol>
表里的 −8% / −12% 价位按<b>今天收盘</b>估算，明天开盘买了之后请用<b>你的买价</b>重算。
<div style="margin-top:6px;color:#555;font-size:12px;">
<b>20 年回测（{b['n']:,} 笔，2006–2026，全市场平均每年约 {b['per_year']} 笔）：</b>
每笔平均比同期买 SPY 多赚 <b>{b['ex']:+.2f}%</b>（每投入 $1 万约多 ${b['ex'] * 100:.0f}；加了 −12% 保护单是 {b['ex_hard']:+.2f}%）。
胜率只有约 {b['win']}%：大部分笔小亏，靠少数大涨赚钱，所以一定要守规则、不挑。
放进账户（这一段是<b>没有</b>「SPY 跌破 200 天线不买」、闲钱放 SPY 的原版；加上这条规则、闲钱放 QQQ 是每年 +19.3%，一直拿 QQQ +14.4%）：每年平均 <b>{b['cagr']:+.1f}%</b>，一直拿 SPY {b['spy_cagr']:+.1f}%；2006–2015 {b['h1']:+.1f}%（SPY {b['h1_spy']:+.1f}%）、2016–2026 {b['h2']:+.1f}%（SPY {b['h2_spy']:+.1f}%），两段随机挑 10 次都赢。
最大回落 {b['maxdd']}%（SPY {b['spy_maxdd']}%），一样会跌一半。
RS 门槛放宽到 80，2016–2026 就 10 次全输 SPY，所以只买 ≥ {BEST_RS_MIN}。
回测只有今天还在交易的股票（幸存者偏差），真实结果会差一些；小账户每张单 $1 手续费会吃掉不少（$2,000 账户要注意）。</div></div>"""

    best_drop_note = (f'<p style="margin:4px 0 8px;color:#666;font-size:12px;">没列入：{"、".join(link(x) for x in best_dropped)}（RS ≥ {BEST_RS_MIN}，'
                      '但不算「业绩/催化剂」只有 3 项优势。20 年回测没有这一项，所以 A0 不算它；这些仍在下面的 META 回调就绪名单）。</p>') if best_dropped else ""
    best_head, best_body = best_rules.split('<div style="margin:0 0 8px;padding:10px 14px;background:#F1F8E9;', 1)
    best_body = '<div style="margin:0 0 8px;padding:10px 14px;background:#F1F8E9;' + best_body

    def brk_tbl(rows):
        if not spy200 or spy200[0] <= spy200[1]:
            return '<p style="color:#C62828;">今天 SPY 不在 200 天线上：这个系统不开新仓（回测里只在 SPY 站上 200 天线时有优势）。</p>'
        if not rows:
            return '<p style="color:#777;">今天没有放量突破 50 日高的股票。</p>'
        body = ""
        for r in rows:
            b_ = r["brk"]
            wup = '<b style="color:#2E7D32;">✔ 升势</b>' if b_["wup"] else '<span style="color:#888;">否</span>'
            body += (f'<tr><td {td}>{name(r)}</td><td {td}>{h.escape(r["industry"][:20])}</td><td {td}><b>{r["close"]}</b></td>'
                     f'<td {td}>{b_["level"]}</td><td {td}>{b_["vrel"]}x</td>'
                     f'<td {td}>{wup}</td>'
                     f'<td {td}>{r.get("rs") or "—"}</td><td {td}>{er(r)}</td></tr>')
        return wrap(("股票", "行业", "今天收盘", "突破的 50 日高", "量 / 20 日均量", "周线升势", "RS", "业绩"), body)

    brk_rules = f"""<div style="margin:0 0 8px;padding:10px 14px;background:#F1F8E9;border:1px solid #C5E1A5;border-radius:6px;font-size:13px;line-height:1.7;">
<b>大周期（日线）找信号，小周期（2 小时）找买点：</b>
<ol style="margin:4px 0 6px;padding-left:20px;">
<li><b>信号（日线）：</b>今天收盘突破前 50 天最高价、成交量 ≥ 20 日均量 2 倍，股票在升势（收盘 &gt; 50 天线 &gt; 200 天线、50 天线向上），SPY 在 200 天线上。周线也在升势的优先（表里排前面）。</li>
<li><b>买点（2 小时图）：</b>之后 5 个交易日内，某一天第一根 2 小时K线（美东 09:30–11:30）的最高价，被之后的 2 小时K线<b>收盘突破</b>就买（收盘价 = 买价）。5 天内没出现就不买。Telegram 盘中会提醒。</li>
<li><b>卖：</b>收盘比买价跌 15% → 第二天开盘卖；否则拿满 {BRK_HOLD} 个交易日。<b>不要</b>用 1 / 2 / 4 小时的移动止损（回测会把赚钱的股票提早卖掉，结果变亏）。</li></ol>
<a href="img/mtf/brk_rklb.png" target="_blank">看图例（RKLB）</a> · <a href="img/mtf/brk_gehc.png" target="_blank">没出现就不买的例子（GEHC）</a>
<div style="margin-top:6px;color:#555;font-size:12px;">
<b>回测：</b>3 年（2023-12 起，{MTF_BT['brk_n']:,} 个信号）每笔比同期 SPY 多赚 <b>{MTF_BT['brk_2h']:+.2f}%</b>（次日开盘买 {MTF_BT['brk_d0']:+.2f}%），少买约 25%、合计赚得更多；
21 年日线版（2005–2026）次日开盘买 {MTF_BT['brk_21y']:+.2f}%、加周线升势 {MTF_BT['brk_21y_w']:+.2f}%。每投入 $1 万，+1% ≈ 多 $100。
胜率约一半，靠少数大涨赚钱；回测只有今天还在交易的股票，真实结果会差一些。这里的股票池是网站的选股池（市值 ≥ 30 亿、股价 ≥ 10），比回测窄。</div></div>"""

    def pre_tbl(rows):
        if not spy200 or spy200[0] <= spy200[1]:
            return '<p style="color:#C62828;">今天 SPY 不在 200 天线上：这个名单不列（回测里只在 SPY 站上 200 天线时有优势）。</p>'
        if not rows:
            return '<p style="color:#777;">今天没有符合条件的股票。</p>'
        body = ""
        for r in rows:
            p_ = r["pre"]
            body += (f'<tr><td {td}>{name(r)}</td><td {td}>{h.escape(r["industry"][:20])}</td><td {td}>{r["close"]}</td>'
                     f'<td {td}><b style="color:#1B5E20;">{p_["level"]}</b></td><td {td}>{p_["dist"]}%</td>'
                     f'<td {td}>{p_["need"] / 1e6:.2f}M 股<br><span style="color:#888;font-size:11px;">平常 {p_["avgv"] / 1e6:.2f}M</span></td>'
                     f'<td {td}>{p_["tight"]}%</td><td {td}>{p_["dry"]}%</td><td {td}>{er(r)}</td></tr>')
        return wrap(("股票", "行业", "今天收盘", "突破价<br>（50 日最高）", "还差", "当天要有的成交量<br>（20 日均量 × 2）",
                     "近 10 天振幅<br>÷ 之前 30 天", "近 5 天量<br>÷ 50 日均量", "业绩"), body)

    q = PRE_BT
    pre_rules = f"""<div style="margin:0 0 8px;padding:10px 14px;background:#F1F8E9;border:1px solid #C5E1A5;border-radius:6px;font-size:13px;line-height:1.7;">
<b>这些股票还没突破，先放进观察；等它放量突破那一刻才买：</b>
<ol style="margin:4px 0 6px;padding-left:20px;">
<li><b>名单（每天收盘后）：</b>股票在升势（收盘 &gt; 50 天线 &gt; 200 天线、50 天线向上），收盘离 50 日最高价 5% 以内还没突破，
最近 10 天振幅比之前 30 天小（&lt;80%），最近 5 天成交量低于 50 日均量；SPY 在 200 天线上。符合的按 RS Rating 取前 {PRE_SHOW} 只。</li>
<li><b>买点（盘中）：</b>之后 5 个交易日内，价格穿过<b>突破价</b>，而且到那时的累计成交量 ≥ 这只股票「平常到这个时候」的 <b>2 倍</b>
（Telegram「盘中买点提醒」每 30 分钟检查一次，用已收完的 60 分钟K线）。提醒到了才买；<b>只穿过、量没跟上不要买</b>。</li>
<li><b>卖：</b>和 A3 一样：收盘比买价跌 15% → 第二天开盘卖；否则拿满 {BRK_HOLD} 个交易日。</li></ol>
<div style="margin-top:6px;color:#555;font-size:12px;">
<b>回测：</b>3 年 60 分钟数据（2023-12 至 2026-10，{q['r1_n']:,} 次提醒）提醒到了就买，每笔比同期买 SPY 多赚 <b>{q['r1']:+.2f}%</b>（每投入 $1 万约多 ${q['r1'] * 100:.0f}）；
同一期间 A3「第二天开盘买」{q['a3_same']:+.2f}%、名单股「收盘确认后第二天开盘买」{q['n_same']:+.2f}%。<b>但 3 年样本统计上还不算可靠</b>（t = {q['r1_t']}，一般要 ≥2）。
20 年日线近似版 {q['iv20']:+.2f}%（偏乐观：用了收盘才知道的全天成交量）；不看成交量一穿过就买只有 {q['i20']:+.2f}%，因为假突破（收盘跌回突破价下）平均 {q['fake']:+.2f}%。
提醒大多在开盘第一小时出现；约 {q['fail_pct']}% 的提醒当天收盘会跌回突破价下面，事先分不出来，照规则卖就好。
每天符合名单条件的股票里，5 天内真的放量突破的只有约 {q['hit_vol']}%，所以多数股票不会触发。回测只有今天还在交易的股票，真实结果会差一些。
<a href="https://github.com/yeohkj-dev/jlaw-daily-report/tree/main/回测/K线形态" target="_blank" rel="noopener">回测程序 prebrk_bt.py / prebrk_60.py</a></div></div>"""

    def vcp_tbl(rows):
        if not rows:
            return '<p style="color:#777;">今天没有符合条件的股票。</p>'
        body = ""
        for r in rows:
            v = r["vcp"]
            rc = "#2E7D32" if v["risk"] <= VCP_MAX_RISK else "#C62828"
            body += (f'<tr><td {td}>{name(r)}</td><td {td}>{h.escape(r["industry"][:20])}</td><td {td}>{r["close"]}</td>'
                     f'<td {td}><b>{v["pivot"]}</b></td><td {td}>{v["ext"]}%</td><td {td}>{v["stop"]}</td>'
                     f'<td {td}><span style="color:{rc};">{v["risk"]}%</span></td><td {td}><b>{v["score"]}/8</b></td><td {td}>{v["status"]}</td>'
                     f'<td {td}>{shares_per_100k(v["pivot"], v["stop"])}</td><td {td}>{er(r)}</td><td {tdw}>{h.escape(v["fails"] or "—")}</td></tr>')
        return wrap(("股票", "行业", "收盘", "突破点", "距突破点", "建议止损", "止损", "得分", "状态", "每10万股数", "业绩", "未通过项"), body)

    # Stage 名单有 200 多行，用 CSS class 代替内联样式，页面小很多
    st_css = ("<style>.st td{padding:6px 8px;border-bottom:1px solid #eee;white-space:nowrap}.st a{color:#1565C0;text-decoration:none;font-weight:700}"
              ".st small{color:#888;font-size:11px}.st u{text-decoration:none;color:#2E7D32}.st s{text-decoration:none;color:#C62828}</style>")

    def sname(r):
        return (f'<a href="{h.escape(tv_url(r["sym"]))}" target="_blank" rel="noopener">{h.escape(r["sym"])} 📈</a>{rs_badge(rs, r["sym"])}'
                f'<br><small>{h.escape(r["name"][:22])}</small>')

    def spc(x):
        return f"<u>{x:+.1f}%</u>" if x > 0 else f"<s>{x:+.1f}%</s>" if x < 0 else f"{x:+.1f}%"

    def swrap(head, body):
        return wrap(head, body).replace("<table ", '<table class="st" ', 1)

    def more(rows, tbl):
        """前 STAGE_SHOW 只直接显示，其余放在展开里。"""
        rows = list(rows)[:STAGE_MAX]
        if not rows:
            return '<p style="color:#777;">今天没有符合条件的股票。</p>'
        out = tbl(rows[:STAGE_SHOW])
        if len(rows) > STAGE_SHOW:
            out += (f'<details style="margin-top:8px;"><summary style="cursor:pointer;color:#1565C0;font-size:13px;">'
                    f'展开其余 {len(rows) - STAGE_SHOW} 只</summary>{tbl(rows[STAGE_SHOW:])}</details>')
        return out

    def s12_tbl(rows):
        body = ""
        for r in rows:
            st = "#2E7D32" if r["status"] == "刚突破" else "#B26A00"
            body += (f'<tr><td>{sname(r)}</td><td>{h.escape(r["industry"][:20])}</td><td>{r["close"]}</td>'
                     f'<td><b>{r["pivot"]}</b></td><td>{spc(r["to_pivot"])}</td><td><b style="color:{st};">{r["status"]}</b></td>'
                     f'<td>{r["vx"]}x</td><td>{r["depth"]}%</td><td>{r["slope200"]:+.1f}%</td>'
                     f'<td>{spc(r["rs6m"])}</td><td><b>{r["score"]}/5</b></td><td>{er(r)}</td></tr>')
        return swrap(("股票", "行业", "收盘", "底部高点", "距高点", "状态", "放量", "底部振幅", "200 天线斜率", "RS 6月", "得分", "业绩"), body)

    def s2_tbl(rows):
        body = ""
        pcol = {"早期": "#2E7D32", "中段": "#555", "后段": "#B26A00"}
        for r in rows:
            days = f'{">" if r["cross_full"] else ""}{r["days_cross"]} 天'
            ext = " <s>远离</s>" if r["extended"] else ""
            flag = " <u>RS新高</u>" if r["rs_high"] else ""
            body += (f'<tr><td>{sname(r)}</td><td>{h.escape(r["industry"][:20])}</td><td>{r["close"]}</td>'
                     f'<td>{spc(r["p1m"])}</td><td>{spc(r["p6m"])}</td><td>{spc(r["rs6m"])}{flag}</td>'
                     f'<td>{r["from_hi"]}%</td><td>{spc(r["to50"])}{ext}</td>'
                     f'<td><b style="color:{pcol[r["phase"]]};">{r["phase"]}</b> <small>{days}</small></td>'
                     f'<td>{er(r)}</td></tr>')
        return swrap(("股票", "行业", "收盘", "1月", "6月", "RS 6月", "距52周高", "距50天线", "阶段", "业绩"), body)

    img = ""
    if png_path and os.path.exists(png_path):
        with open(png_path, "rb") as f:
            img = ('<h3 style="margin:22px 0 8px;">就绪名单的图表</h3>'
                   + fold("展开图表（META：橙色虚线 = 突破位；VCP：橙色虚线 = 突破点；紫色点线 = 建议止损）",
                          f'<img alt="候选股图表" loading="lazy" style="width:100%;border:1px solid #eee;" src="data:image/png;base64,{base64.b64encode(f.read()).decode()}">'))
    hot_html = "".join(f'<li><b>{h.escape(k)}</b>（{len(v)}）：{"、".join(link(x) for x in v[:12])}</li>'
                       for k, v in sorted(hot.items(), key=lambda x: -len(x[1]))[:10]) or "<li>无</li>"
    fresh_html = "".join(f'<li>{link(r["sym"])}（{h.escape(r["industry"][:20])}）{r["mom"]["date"]:%m-%d} '
                         f'<span style="color:#2E7D32;">+{r["mom"]["size"]*100:.0f}%</span>，量 {r["mom"]["vr"]:.1f}x{"，业绩催化" if r["catalyst"] else ""}</li>'
                         for r in fresh_mom[:15]) or "<li>无</li>"
    new_line = (f'<p style="margin:10px 0 0;"><b>新进入就绪名单：</b>{"、".join(link(x) for x in new_names[:20])}</p>' if new_names else "")
    ms_date = f'（大盘报告日期 {ms["date"]}）' if ms else ""
    sec = lambda t, c: f'<h3 style="margin:22px 0 8px;color:{c};">{t}</h3>'
    deal_note = ('<p style="margin:6px 0 0;font-size:12px;color:#555;">📋 所有名单都按 <b>RS Rating</b> 由高到低排。'
                 + (f'已排除 {len(DEALS)} 只被收购的股票（宣布收购后跳涨、之后股价钉在收购价附近，不是真的强势）：'
                    + "、".join(f'<span title="{h.escape(v["reason"])}">{h.escape(k)}</span>' for k, v in sorted(DEALS.items())) if DEALS else "")
                 + '</p>')
    return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>J Law 每日选股 {today}</title></head>
<body style="margin:0;padding:0;background:#f4f5f7;font-family:Arial,'Microsoft YaHei',sans-serif;color:#222;">
<div style="max-width:1080px;margin:0 auto;padding:16px;">
<div style="background:#fff;border-radius:8px;overflow:hidden;border:1px solid #e3e3e3;">
<div style="background:{col[1]};border-left:6px solid {col[0]};padding:16px 18px;">
<div style="font-size:13px;color:#555;">J Law 每日选股 · {today}</div>
<div style="font-size:24px;font-weight:700;margin-top:4px;">META 回调 <span style="color:#2E7D32;">{len(meta_ready)}</span> · VCP 突破 <span style="color:#2E7D32;">{len(vcp_ready)}</span> · 观察 <span style="color:#B26A00;">{len(meta_watch) + len(vcp_watch)}</span></div>
<div style="margin-top:6px;font-size:15px;"><b>大盘：</b><span style="color:{col[0]};font-weight:700;">{h.escape(state)}</span> <span style="color:#777;font-size:12px;">{ms_date}</span></div>
<div style="margin-top:6px;font-size:14px;line-height:1.6;"><b>建议：</b>{advice}</div></div>
<div style="padding:16px 18px;font-size:14px;line-height:1.6;">
<p style="margin:0;"><b>股票池：</b>第二阶段 + 日均成交额 ≥ 1 亿美元 <b>{n_univ}</b> 只 · 有动能事件 <b>{n_mom}</b> 只 · VCP 相对强度层 <b>{n_vcp}</b> 只
<span style="color:#777;font-size:12px;">（1M ≥{s['min1m']:.1f}%、6M ≥{s['min6m']:.1f}%；标普 1M {s['spy1m']:+.1f}%、6M {s['spy6m']:+.1f}%）</span></p>{new_line}{rs_stale(rs)}{deal_note}
{sec(f"A0. ⭐ 回测最佳：META 就绪 + RS Rating ≥ {BEST_RS_MIN}（{len(best)} 只）", "#1B5E20")}{best_head}{best_tbl(best)}{best_drop_note}{fold("📖 怎么买、怎么卖、回测结果（规则每天一样，点开看）", best_body)}
{sec(f"A3. 放量突破 50 日高 · 等 2 小时买点（{len(brk)} 只）", "#1B5E20")}{brk_tbl(brk)}{fold("📖 怎么买、怎么卖、回测结果（规则每天一样，点开看）", brk_rules)}
{sec(f"A4. 即将突破 · 等放量（{len(pre)} 只" + (f"，符合条件 {pre_total} 只里 RS 最高的" if pre_total > len(pre) else "") + "）", "#1B5E20")}{red_line}{pre_tbl(pre)}{fold("📖 怎么买、怎么卖、回测结果（规则每天一样，点开看）", pre_rules)}
{sec("A1. META 回调就绪（动能后低量回调 2–15% 到均线 / 突破位、守在 50 天线上，止损 ≤5%，优势 ≥4）", "#2E7D32")}{meta_tbl(meta_ready[:15])}
{sec("A2. VCP 突破就绪（得分 ≥6、接近突破点、止损 ≤8%）", "#2E7D32")}{vcp_tbl(vcp_ready[:15])}
{sec(f"B. 观察名单（还没到买点：META {len(meta_watch[:10])} 只 · VCP {len(vcp_watch[:10])} 只）", "#B26A00")}
{fold(f"展开 META 观察名单（优势 ≥3，{len(meta_watch[:10])} 只）", meta_tbl(meta_watch[:10]), "#B26A00")}
{fold(f"展开 VCP 观察名单（得分 ≥5，{len(vcp_watch[:10])} 只）", vcp_tbl(vcp_watch[:10]), "#B26A00")}
{st_css}{sec(f"C1. Stage 1 → 2 转换候选（{len(stage12)} 只，先显示前 {STAGE_SHOW} 只）", "#6A1B9A")}
<p style="margin:0 0 6px;font-size:12px;color:#666;line-height:1.6;">底部整理后、快要进入上升阶段的股票：200 天线走平，近 6 个月底部振幅 ≤{BASE_DEPTH}%，股价站上 50 天线且 50 天线转上，RS 近 1 个月转强，股价在底部高点 −8% 至 +10% 之内。得分看 5 项：已突破底部高点、上涨日放量 ≥1.5 倍、站上 200 天线、50 天线接近或高于 200 天线、RS 线接近新高。程序分不清底部（Stage 1）和顶部横盘（Stage 3），两者都是 200 天线走平，请点图看之前是下跌还是上涨。</p>
{more(stage12, s12_tbl)}
{sec(f"C2. Stage 2 名单（{len(stage2)} 只，按 RS Rating 排，先显示前 {STAGE_SHOW} 只）", "#6A1B9A")}
<p style="margin:0 0 6px;font-size:12px;color:#666;line-height:1.6;">已确认的上升阶段：收盘 &gt; 50 天线 &gt; 200 天线，50 和 200 天线都向上，距 52 周高 25% 以内，比 52 周低点高 ≥25%。阶段按 50 天线上穿 200 天线后的天数：早期 ≤60、中段 ≤180、后段 &gt;180。距 50 天线 &gt;25% 标「远离」，不宜追高。这是强势股名单，不是买点，买点仍看上面的 META / VCP。</p>
{more(stage2, s2_tbl)}
{sec(f"D. RS Rating 前 30（{rs['date'] if rs else '—'}，共 {rs['n'] if rs else 0} 只美股排名）", "#1B5E20")}
<p style="margin:0 0 6px;font-size:12px;color:#666;line-height:1.6;">RS Rating（1–99，IBD 式）= 过去一年涨幅（最近一季权重加倍）在约 2,250 只美股里的排名，99 = 赢过 99% 的股票。各名单股票代码旁的 <b>RS</b> 标记是同一个数字：<b style="color:#1B5E20;">≥90</b> 最强、<b style="color:#2E7D32;">≥80</b> 强（Minervini / O'Neil 的门槛）、<b style="color:#C62828;">&lt;50</b> 弱。股票池只含市值 ≥3 亿、日成交额 ≥1,000 万美元的股票，比 IBD 全市场严格，数字可能比 IBD 低几分。这是强势排名，不是买点。</p>
{fold("展开 RS Rating 前 30 名", rs_stale(rs) + rs_top(rs, 30, exclude=DEALS), "#1B5E20")}
<div style="display:flex;flex-wrap:wrap;gap:16px;">
<div style="flex:1 1 360px;">{sec(f"热门产业组（同一行业 ≥{HOT_GROUP_MIN} 只）", "#1F4E78")}<ul style="margin:0;padding-left:20px;">{hot_html}</ul></div>
<div style="flex:1 1 360px;">{sec("近 5 日新的动能事件（等低量回调）", "#1F4E78")}<ul style="margin:0;padding-left:20px;">{fresh_html}</ul></div></div>
{img}
<p style="margin:14px 0 0;font-size:12px;color:#555;">📈 点股票代码会在新分页打开 TradingView 日线图，方便研究形态。</p>
<h3 style="margin:22px 0 6px;">下单前仍须人工确认</h3>
<ul style="margin:0;padding-left:20px;">
<li>META 回调：动能要有催化剂（业绩、指引、新产品、主题），回调成交量明显萎缩，股价守在 10/20 天线或突破位区间（均线是区间，不是一条线）</li>
<li>VCP 突破：最后收缩 &lt; 10%，带量突破才买，高于突破点 5% 不追</li>
<li>止损 3–5%（META）/ ≤ 8%（VCP），目标 ≥ 3–5R；单笔风险约账户 {RISK_PER_TRADE*100:.2f}%（「每10万股数」按此计算）</li>
<li>同组其他股票也强才可靠；<span style="color:#C62828;">⚠</span> 14 天内有业绩不建大仓；大盘不利时降低仓位</li></ul></div>
<div style="padding:12px 18px;background:#fafafa;border-top:1px solid #eee;font-size:11px;color:#888;line-height:1.5;">
动能事件 = 近 30 日内单日 ≥8%（市值 ≥2,000 亿为 5%）或跳空 ≥5% 且量 ≥1.5 倍，或 3 日 ≥12% 且连续放量。低量回调 = 回调期均量 &lt; 动能日量 60% 且 ≤ 50 日均量 1.1 倍。
均线支撑 = 距 10/20 SMA 或 20 EMA ≤3%。突破位 = 动能前 40 日最高点。RS = 近 126 日 RS 线 5% 内新高，或近 20 日标普下跌日平均跑赢标普。周线 20 周线以 100 日均线近似。
热门产业组 = 同一细分行业 ≥3 只有动能事件或通过相对强度层。依据 TTT 课程与 J Law 2026 年 Chart Fanatics 访问整理的程序化近似。<br>仅供学习，不构成投资建议。</div>
</div></div></body></html>"""


if __name__ == "__main__":
    main()
