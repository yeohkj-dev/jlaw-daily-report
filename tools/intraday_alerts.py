"""盘中买点提醒（Telegram）：美股交易时段每 30 分钟检查一次「等 2 小时买点」名单（每日选股/pending.json）。

多时间框架研究（回测/mtf/）：日线出信号（大周期），之后 5 个交易日内在 2 小时图上找买点（小周期）：
  BRK 放量突破 50 日高：当天第一根 2 小时K线（美东 09:30–11:30）的最高价，被之后的 2 小时K线收盘突破
  A0  META + RS ≥ 90：2 小时K线收盘重新站上 2 小时 20 EMA（前一根在 20 EMA 下面）
  PRE 即将突破（等放量，回测/K线形态/prebrk_60.py）：今天最高价穿过突破价，而且到最近一根已收完的 60 分钟K线为止，
      累计成交量 ≥ 这只股票前 20 天「同一时间为止」累计量平均的 2 倍 → 用那根K线的收盘价当买价
只看已经收完的 2 小时K线（11:30、13:30、15:30、16:00 收）。同一只股票同一天只提醒一次（早报/_intraday_sent.json）。
价格用 Yahoo 60 分钟K线合成，再和 TradingView 现价核对（差 >1% 会在信息里标 ⚠）。
用法：python intraday_alerts.py [输出目录] [--dry-run] [--force-date YYYY-MM-DD --force-time HH:MM --pending 文件]（后面三个是测试用）
仅供学习，不构成投资建议。
"""
import datetime as dt
import html
import json
import os
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import tv_scan, yahoo_chart
import news_digest as nd
from telegram_send import split
import tg_style as tg

argv = sys.argv[1:]
DRY = "--dry-run" in argv
args = [a for i, a in enumerate(argv) if not a.startswith("--") and not (i and argv[i - 1] in ("--pending", "--force-time", "--force-date"))]
OUT_DIR = args[0] if args else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PENDING = argv[argv.index("--pending") + 1] if "--pending" in argv else os.path.join(OUT_DIR, "每日选股", "pending.json")
SENT = os.path.join(OUT_DIR, "早报", "_intraday_sent.json")
TV = "https://www.tradingview.com/chart/?symbol="


def bars_2h(sym):
    """Yahoo 60 分钟K线 → 美东每天从 09:30 开始的 2 小时K线：[(日期, 开始, 结束, o, h, l, c)]，并附 20 EMA。"""
    bars, _ = yahoo_chart(sym.replace(".", "-"), "1mo", "60m")
    days = {}
    for b in bars:
        e = nd.to_et(dt.datetime.fromtimestamp(b["t"], dt.timezone.utc)).replace(tzinfo=None)
        if dt.time(9, 30) <= e.time() < dt.time(16, 0):
            days.setdefault(e.date(), []).append(dict(b, et=e))
    out = []
    for d in sorted(days):
        bs = days[d]
        for i in range(0, len(bs), 2):
            ch = bs[i:i + 2]
            end = min(ch[-1]["et"] + dt.timedelta(minutes=60), ch[-1]["et"].replace(hour=16, minute=0))
            out.append(dict(day=d, start=ch[0]["et"], end=end, o=ch[0]["o"], h=max(x["h"] for x in ch),
                            l=min(x["l"] for x in ch), c=ch[-1]["c"]))
    k, e = 2 / 21, None
    for b in out:
        e = b["c"] if e is None else b["c"] * k + e * (1 - k)
        b["ema"] = e
    return out


PACE = 2.0      # 即将突破：成交量要跑在平常的几倍速度上


def check_pre(p, now_et):
    """即将突破：用已收完的 60 分钟K线。回传 dict(c=买价, start, end, why) 或 None。"""
    if str(now_et.date()) <= p["sig"]:
        return None
    bars, _ = yahoo_chart(p["sym"].replace(".", "-"), "3mo", "60m")
    days = {}
    for b in bars:
        e = nd.to_et(dt.datetime.fromtimestamp(b["t"], dt.timezone.utc)).replace(tzinfo=None)
        if dt.time(9, 30) <= e.time() < dt.time(16, 0):
            days.setdefault(e.date(), []).append(dict(b, et=e, end=min(e + dt.timedelta(minutes=60), e.replace(hour=16, minute=0))))
    today = [b for b in days.get(now_et.date(), []) if b["end"] <= now_et]
    if not today:
        return None
    prev = [d for d in sorted(days) if d < now_et.date()][-20:]
    full = [days[d] for d in prev if len(days[d]) >= 6]
    if len(full) < 10:
        return None
    # 数据核对：Yahoo 有些股票的 60 分钟数据是别的证券 → 信号日那天 60 分钟最后收盘要和日线收盘差 ≤2%
    sig = dt.date.fromisoformat(p["sig"])
    if sig in days and p.get("close") and abs(days[sig][-1]["c"] / p["close"] - 1) > 0.02:
        return None
    n = len(today)
    usual = sum(sum(x["v"] for x in d[:n]) for d in full) / len(full)      # 平常到这根K线为止的累计量
    cum, hi = 0, 0
    for k, b in enumerate(today):
        cum += b["v"]
        hi = max(hi, b["h"])
        usual_k = sum(sum(x["v"] for x in d[:k + 1]) for d in full) / len(full)
        if hi > p["level"] and usual_k and cum >= PACE * usual_k:
            return dict(c=b["c"], start=b["et"], end=b["end"], pace=cum / usual_k,
                        why=f"穿过突破价 {p['level']:.2f}，到 {b['end']:%H:%M} 的成交量是平常这个时候的 {cum / usual_k:.1f} 倍")
    return None


def check(p, now_et):
    """返回触发的那根 2 小时K线（今天、已收完、信号日之后），没有就 None。"""
    if p["kind"] == "PRE":
        return check_pre(p, now_et)
    bars = [b for b in bars_2h(p["sym"]) if b["end"] <= now_et]
    today = [b for b in bars if b["day"] == now_et.date()]
    if not today or str(now_et.date()) <= p["sig"]:
        return None
    if p["kind"] == "BRK":
        first = today[0]
        for b in today[1:]:
            if b["c"] > first["h"]:
                return dict(b, why=f"第一根 2 小时K线高点 {first['h']:.2f} 被收盘突破")
        return None
    for i, b in enumerate(bars):
        if b["day"] != now_et.date() or i == 0:
            continue
        prev = bars[i - 1]
        if prev["c"] < prev["ema"] and b["c"] > b["ema"]:
            return dict(b, why=f"2 小时收盘 {b['c']:.2f} 重新站上 20 EMA {b['ema']:.2f}")
    return None


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    now = dt.datetime.now(dt.timezone.utc)
    now_et = nd.to_et(now).replace(tzinfo=None)
    if "--force-date" in argv:                               # 测试：重播过去某一天
        y, m, d = map(int, argv[argv.index("--force-date") + 1].split("-"))
        now_et = now_et.replace(year=y, month=m, day=d)
    if "--force-time" in argv:
        hh, mm = argv[argv.index("--force-time") + 1].split(":")
        now_et = now_et.replace(hour=int(hh), minute=int(mm))
    try:
        pend = json.load(open(PENDING, encoding="utf-8"))
    except (OSError, ValueError):
        print("没有「等 2 小时买点」名单")
        return 0
    try:
        sent = json.load(open(SENT, encoding="utf-8"))
    except (OSError, ValueError):
        sent = {}
    today = str(now_et.date())
    done = set(sent.get(today, []))
    hits = []
    for p in pend:
        key = f"{p['kind']}:{p['sym']}"
        if key in done:
            continue
        try:
            b = check(p, now_et)
        except Exception as ex:
            print(p["sym"], "取不到 60 分钟数据：", type(ex).__name__)
            continue
        if b:
            hits.append((p, b))
    print(f"美东 {now_et:%m-%d %H:%M}：检查 {len(pend)} 只，触发 {len(hits)} 只", [p["sym"] for p, _ in hits])
    if not hits:
        return 0
    # 和 TradingView 现价核对
    tvp = {}
    try:
        rows = tv_scan({"symbols": {"tickers": [f"{p['ex']}:{p['sym']}" if p["ex"] else p["sym"] for p, _ in hits]}, "columns": ["name", "close"]})
        tvp = {r["d"][0]: r["d"][1] for r in rows}
    except Exception:
        pass
    # 大盘灯号（J Law 大盘体温计，网站「最终灯号」也会看量化，较严）：红灯时提醒只观察
    try:
        st = open(os.path.join(OUT_DIR, "大盘报告", "大盘历史.csv"), encoding="utf-8-sig").read().strip().splitlines()[-1].split(",")[1]
    except (OSError, IndexError):
        st = ""
    light = {"🔴": ("red", "红灯：只观察，先不买"), "🟡": ("yellow", "黄灯：少买、半仓"), "🟢": ("green", "绿灯：可以照规则买")}.get(st[:1], (None, ""))
    L = [f"<b>🔔 盘中买点 · 美东 {now_et:%m-%d %H:%M}</b>（马来西亚 {now_et.replace(tzinfo=nd.et_offset(now_et)).astimezone(dt.timezone(dt.timedelta(hours=8))):%H:%M}）",
         f"🚦 大盘 <b>{html.escape(st)}</b> · {light[1]}" if st else ""]
    for p, b in hits:
        px = b["c"]
        stop = px * (1 - p["stop_pct"])
        url = TV + urllib.parse.quote(f"{p['ex']}:{p['sym']}" if p["ex"] else p["sym"], safe=":")
        sym = f"<a href=\"{html.escape(url)}\"><b>{html.escape(p['sym'])}</b></a>"
        t = tvp.get(p["sym"])
        if p["kind"] == "PRE":
            chk = "" if not t else (f" · TradingView 现价 {t:.2f}" if abs(t / px - 1) <= 0.015 else f"\n⚠ TradingView 现价 {t:.2f}，已经离提醒价超过 1.5%，请先看图")
            back = "\n⚠ 现价已跌回突破价下面" if t and t < p["level"] else ""
            L += tg.section(f"🚀 {html.escape(p['sym'])} · 正在放量突破（即将突破名单，RS {p.get('rs') or '—'}）", [
                f"{sym} 买点 <b>{px:.2f}</b>　收盘跌破 <b>{stop:.2f}</b>（−{p['stop_pct'] * 100:.0f}%）就卖{chk}{back}",
                f"<i>{html.escape(b['why'])}</i>",
                f"<i>否则拿 60 个交易日 · 约 36% 的提醒当天收盘会跌回突破价下，照规则卖就好 · 名单日 {p['sig'][5:]}</i>"])
            continue
        name = "放量突破 50 日高" if p["kind"] == "BRK" else f"A0 · META + RS {p.get('rs') or '≥90'}"
        chk = "" if not t else (f" · TradingView 现价 {t:.2f}" if abs(t / px - 1) <= 0.01 else f"\n⚠ TradingView 现价 {t:.2f}，和 2 小时收盘差超过 1%，请先看图")
        hard = f"　预挂保护单 <b>{px * (1 - p['hard_pct']):.2f}</b>（−{p['hard_pct'] * 100:.0f}%）" if p.get("hard_pct") else ""
        L += tg.section(f"🟢 {html.escape(p['sym'])} · {name}", [
            f"{sym} 2 小时买点 <b>{px:.2f}</b>　收盘跌破 <b>{stop:.2f}</b>（−{p['stop_pct'] * 100:.0f}%）就卖{hard}{chk}",
            f"<i>{html.escape(b['why'])}（{b['start']:%H:%M}–{b['end']:%H:%M} 美东）</i>",
            f"<i>否则拿 60 个交易日 · 信号日 {p['sig'][5:]}</i>"])
    # $2,000 模拟账户（tools/paper_trade.py，2026-12-07 至 12-31）：照最终灯号买入；--dry-run 时不记录
    try:
        import paper_trade
        pt = paper_trade.buy(OUT_DIR, hits, now_et, save_it=not DRY)
    except Exception as ex:
        pt = [f"💼 模拟账户：记录失败（{type(ex).__name__}）"]
        print("模拟交易失败：", ex)
    if pt:
        L += tg.section("💼 $2,000 模拟账户", pt)
    L += ["", tg.FOOT]
    text = "\n".join(L)
    if DRY:
        print(text)
        return 0
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip(), os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat:
        print("没有设置 TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID，跳过发送")
        return 0
    parts = split(text)
    for i, part in enumerate(parts):
        msg = {"chat_id": chat, "text": part, "parse_mode": "HTML", "disable_web_page_preview": "true"}
        if i == len(parts) - 1:                                   # 最后一则下面加按钮（每日报告、仓位计算）
            msg["reply_markup"] = json.dumps({"inline_keyboard": tg.buttons(light[0])}, ensure_ascii=False)
        data = urllib.parse.urlencode(msg).encode()
        try:
            r = json.load(urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=data, timeout=30))
        except Exception as ex:
            print("Telegram 发送失败：", type(ex).__name__)
            return 1
        if not r.get("ok"):
            print("Telegram 发送失败：", r.get("description"))
            return 1
    sent = {k: v for k, v in sent.items() if k >= str(now_et.date() - dt.timedelta(days=10))}
    sent[today] = sorted(done | {f"{p['kind']}:{p['sym']}" for p, _ in hits})
    os.makedirs(os.path.dirname(SENT), exist_ok=True)
    json.dump(sent, open(SENT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("已发送")
    return 0


if __name__ == "__main__":
    sys.exit(main())
