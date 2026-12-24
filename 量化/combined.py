"""综合观察名单：量化红绿灯 + J Law 每日选股 + Luk 选股，合成一张「今天怎么做」清单。

读：量化/data/results.json、signals.json、stocks/*.json（run.py 产生）
    每日选股/<最新>.csv 和 .md（J Law）、Luk选股/<最新>.json
写：量化/data/combined.html（分页内容）
2026-12-24 起不再用K线形态（20 年回测没有一种有效，用户决定拿掉）；「要小心」只看收盘跌破 50 日线。
VCP「就绪」= 快到突破点，还不是买点（J Law：带量突破才买）→ 放「等买点」；收盘站上突破点且量 ≥ 50 日均量 1.5 倍那天才算买点。
"""
import glob
import html
import json
import os
import re
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(HERE, "data")
sys.path.insert(0, os.path.join(ROOT, "tools"))
from rs_rating import load as rs_load, badge as rs_badge, stale_note as rs_stale, tv_link   # noqa: E402
RS = rs_load()

VCP_VOL = 1.5         # VCP 突破要带量：当天成交量 ≥ 50 日均量的 1.5 倍

o = json.load(open(os.path.join(DATA, "results.json"), encoding="utf-8"))
S = json.load(open(os.path.join(DATA, "signals.json"), encoding="utf-8"))
qgate = S["now"]["gate"]
# J Law 大盘状态（大盘报告/大盘历史.csv 最后一行）。两个灯取较严的那个。
jstate, jdate = "", ""
hist = os.path.join(ROOT, "大盘报告", "大盘历史.csv")
if os.path.exists(hist):
    last = open(hist, encoding="utf-8-sig").read().strip().splitlines()[-1].split(",")
    jstate = last[1] if len(last) > 1 else ""
    jdate = last[0]
ORDER = ["现金", "谨慎", "进攻"]
jgate = {"🟢": "进攻", "🟡": "谨慎", "🔴": "现金"}.get(jstate[:1])
gate = min([qgate] + ([jgate] if jgate else []), key=ORDER.index)

# ---------------------------------------------------------------- J Law
csv = sorted(glob.glob(os.path.join(ROOT, "每日选股", "*.csv")))[-1]
jl = pd.read_csv(csv, encoding="utf-8-sig")
md = open(csv[:-4] + ".md", encoding="utf-8").read()
m = re.search(r"1M ≥([\d.]+)%、6M ≥([\d.]+)%", md)
min1m, min6m = (float(m.group(1)), float(m.group(2))) if m else (0.0, 0.0)
JL = {}
for _, r in jl.iterrows():
    t = r["代码"]
    if r.get("就绪") == "META":
        JL[t] = ("META 回调就绪", r["META止损"])
    elif r.get("就绪") == "VCP":
        JL[t] = ("VCP 就绪", r["VCP止损"])
    elif pd.notna(r["META优势"]) and r["META优势"] >= 3 and r["META止损%"] <= 8:
        JL[t] = ("META 观察", r["META止损"])
    elif (r["得分(8)"] >= 5 and r["VCP状态"] in ("等突破", "刚突破")
          and r["1个月%"] >= min1m and r["6个月%"] >= min6m):      # 和每日选股的 VCP 观察同条件（以前多了「止损 ≤8%」，几乎全被挡掉）
        JL[t] = ("VCP 观察", r["VCP止损"])
JL_NAME = dict(zip(jl["代码"], jl["名称"]))
JL_IND = dict(zip(jl["代码"], jl["行业"]))
VCP_PIVOT = dict(zip(jl["代码"], jl["VCP突破点"]))
VCP_STATUS = dict(zip(jl["代码"], jl["VCP状态"]))

# ---------------------------------------------------------------- Luk
LUK = {}
lj = sorted(glob.glob(os.path.join(ROOT, "Luk选股", "*.json")))
LUKN = {"strong": "Luk 强势", "gap": "Luk 跳空", "leader": "Luk 龙头"}
if lj:
    for k, names in json.load(open(lj[-1], encoding="utf-8"))["lists"].items():
        for t in names:
            LUK.setdefault(t, []).append(LUKN.get(k, k))

# ---------------------------------------------------------------- 量化动量名单
Q = {c["t"]: c for c in S["now"]["cands"]}

# ---------------------------------------------------------------- 每只股票
# 被收购的股票（每日选股/deals.json：宣布收购后股价钉在收购价附近）不放进综合名单
try:
    DEALS = json.load(open(os.path.join(ROOT, "每日选股", "deals.json"), encoding="utf-8")).get("deals", {})
except (OSError, ValueError):
    DEALS = {}
rows, skipped = [], []
for t in sorted(set(JL) | set(LUK) | set(Q)):
    if t in DEALS:
        continue
    p = os.path.join(DATA, "stocks", t + ".json")
    if not os.path.exists(p):
        skipped.append(t)
        continue
    d = json.load(open(p))
    df = pd.DataFrame({k: d[k] for k in "ohlcv"}, index=pd.to_datetime(d["d"])).dropna()
    if len(df) < 260:
        skipped.append(t)
        continue
    c = df["c"]
    vrel = df["v"].iloc[-1] / df["v"].rolling(50).mean().iloc[-1]
    close, ma50, ma200 = c.iloc[-1], c.rolling(50).mean().iloc[-1], c.rolling(200).mean().iloc[-1]
    q = Q.get(t)
    qbuy = [s.replace(" ✓", "") for s in (q["setup"] if q else []) if "✓" in s]
    jl_tag, jl_stop = JL.get(t, (None, None))
    systems = []
    if jl_tag: systems.append("J Law")
    if q: systems.append("量化")
    if t in LUK: systems.append("Luk")
    # VCP：收盘站上突破点、而且带量，才算买点；只是「就绪」= 等突破
    pivot = VCP_PIVOT.get(t)
    vcp_ready = jl_tag == "VCP 就绪" and pd.notna(pivot)
    vcp_brk = bool(vcp_ready and close > pivot and vrel >= VCP_VOL)
    buys = (["META 回调就绪"] if jl_tag == "META 回调就绪" else []) + ([f"VCP 带量突破 {pivot:.2f}（量是平常的 {vrel:.1f} 倍）"] if vcp_brk else []) + qbuy
    stop = jl_stop if jl_tag and pd.notna(jl_stop) else (q["stop"] if q else None)

    if close < ma50:
        grade = "C"
        why = "收盘在 50 日线下面"
    elif buys:
        grade = "A"
        why = "买点出现：" + "、".join(buys)
    elif vcp_ready:
        grade = "B"
        why = (f"VCP 就绪：等带量突破 {pivot:.2f}（还差 {(pivot / close - 1) * 100:.1f}%）" if close <= pivot else
               f"VCP 就绪：已站上 {pivot:.2f}，但量只有平常的 {vrel:.1f} 倍（要 ≥ {VCP_VOL} 倍），还不算")
    elif len(systems) >= 2:
        grade = "B"
        why = "多个系统同时看好，还没到买点"
    else:
        continue      # 只在一个名单、也没买点：不显示，免得太长
    rows.append(dict(t=t, name=JL_NAME.get(t, ""), ind=JL_IND.get(t) or "", grade=grade, why=why,
                     systems=systems, jl=jl_tag, luk=LUK.get(t, []), qrank=q["rank"] if q else None,
                     close=close, ma50=ma50, stop=stop,
                     score=len(systems) * 10 - (q["rank"] / 100 if q else 0)))

# 每一组里按 RS Rating 由高到低排（用户 2026-11-11 要求；没有 RS 的放最后，同分再按几个系统看好）
rs_of = lambda t: ((RS or {}).get("stocks", {}).get(t) or {}).get("rating") or 0
rows.sort(key=lambda r: (-rs_of(r["t"]), -r["score"]))
A = [r for r in rows if r["grade"] == "A"]
B = [r for r in rows if r["grade"] == "B"]
C_all = [r for r in rows if r["grade"] == "C" and ("J Law" in r["systems"] or "量化" in r["systems"])]
C = C_all[:15]   # 只看 J Law / 量化名单里的，最多 15 只

# ---------------------------------------------------------------- HTML
LIGHT = {"进攻": ("#2E7D32", "🟢 绿灯"), "谨慎": ("#B26A00", "🟡 黄灯"), "现金": ("#C62828", "🔴 红灯")}
fg, light = LIGHT[gate]
size = {"进攻": "正常仓位", "谨慎": "半仓", "现金": "红灯：先不买，只观察"}[gate]
date = S["now"]["date"]


def chips(r):
    out = []
    if r["jl"]:
        out.append(f'<span class="ch jl">{html.escape(r["jl"])}</span>')
    if r["qrank"]:
        out.append(f'<span class="ch q">量化动量 #{r["qrank"]}</span>')
    for x in r["luk"]:
        out.append(f'<span class="ch ch-lk">{html.escape(x)}</span>')
    return " ".join(out)


def table(rs, action):
    if not rs:
        return '<div class="empty">今天没有。</div>'
    body = ""
    for r in rs:
        stop = f'{r["stop"]:.2f}<small>（比收盘低 {1 - r["stop"] / r["close"]:.0%}）</small>' if r["stop"] and r["stop"] < r["close"] else "—"
        body += (f'<tr><td>{tv_link(r["t"], RS)}{rs_badge(RS, r["t"])}<div class="sub">{html.escape(str(r["name"])[:22])}</div></td>'
                 f'<td>{chips(r)}<div class="sub">{html.escape(r["why"])}</div></td>'
                 f'<td class="num">{r["close"]:.2f}</td><td class="num">{stop}</td><td>{action(r)}</td></tr>')
    return ('<div class="tw"><table><tr><th>股票</th><th>哪些系统看好 / 原因</th><th class="num">收盘</th>'
            f'<th class="num">止损</th><th>怎么做</th></tr>{body}</table></div>')


actA = (lambda r: "明天开盘买，" + ("半仓" if gate == "谨慎" else "正常仓位") + "，马上设止损") if gate != "现金" else (lambda r: "红灯：先不买，放进观察；转黄灯再买")
actB = lambda r: "放进观察，等买点出现"
actC = lambda r: "有持有的话：照你那笔的卖出规则，别加码；没有就别买"

TAB = f"""<style>
.cw{{max-width:1080px;margin:0 auto;padding:4px 16px 24px;font-size:14px;line-height:1.65;color:#222}}
.cw .card{{background:#fff;border:1px solid #e3e6eb;border-radius:12px;padding:14px 16px;margin:12px 0}}
.cw h3{{margin:0 0 4px;font-size:17px}}.cw .sub{{color:#666;font-size:12px}}.cw .empty{{color:#666;padding:6px 0}}
.cw .tw{{overflow-x:auto}}.cw table{{border-collapse:collapse;width:100%;font-size:13.5px}}
.cw th,.cw td{{padding:7px 8px;border-bottom:1px solid #eee;text-align:left;vertical-align:top}}.cw th{{color:#666;font-size:12px;white-space:nowrap}}
.cw .num{{text-align:right;white-space:nowrap}}
.cw .ch{{display:inline-block;font-size:11.5px;padding:1px 7px;border-radius:99px;margin:1px 2px 1px 0;white-space:nowrap}}
.cw .jl{{background:#E3F2FD;color:#0D47A1}}.cw .q{{background:#EDE7F6;color:#4527A0}}.cw .ch-lk{{background:#FFF3E0;color:#E65100}}
.cw .up{{background:#E8F5E9;color:#1B5E20}}.cw .dn{{background:#FDECEA;color:#B71C1C}}
</style>
<div class="cw">
<div class="card" style="border:2px solid {fg}">
<div class="sub">综合观察名单（{date} 收盘）· 量化红绿灯 + J Law + Luk</div>
<div style="font-size:22px;font-weight:800;color:{fg}">{light} · {"今天不买新股票，只观察" if gate == "现金" else "今天可以买，用" + size}</div>
<div style="margin-top:2px;font-size:13px">量化红绿灯：<b>{LIGHT[qgate][1]}</b> · J Law 大盘：<b>{html.escape(jstate or "未知")}</b>{"" if not jdate or jdate == date else f'<span style="color:#C62828">（大盘是 {jdate} 的，量化是 {date} 的，日期不同）</span>'} → 两个取较严的</div>
<div style="margin-top:4px">买点出现 <b>{len(A)}</b> 只 · 等买点 <b>{len(B)}</b> 只 · 要小心 <b>{len(C_all)}</b> 只</div>
{rs_stale(RS)}<div class="sub" style="margin-top:4px">怎么排出来的：① 最终灯号（量化和 J Law 大盘取较严的）决定买不买 → ② J Law / 量化动量 / Luk 名单选股（已排除被收购的股票），每组按 RS Rating 由高到低排 → ③ 收盘跌破 50 日线的放进「要小心」。
仓位：各系统用自己的规则（每日选股 A0 = 每只约账户 12.5%、最多 8 只；J Law 原版 = 每笔最多亏账户 0.35%；Luk = 每笔 0.5–1%）；黄灯时减半。{f"<br>有 {len(skipped)} 只在名单里、但量化股票池没有它的日线（或上市不到 1 年），没有列出：{'、'.join(skipped[:12])}{'…' if len(skipped) > 12 else ''}。" if skipped else ""}</div>
</div>
<div class="card"><h3 style="color:#2E7D32">🟢 买点已经出现{"（今天红灯：先观察，不买）" if gate == "现金" else ""}</h3>
<div class="sub">J Law META 回调就绪、VCP 当天带量站上突破点（量 ≥ 50 日均量 {VCP_VOL} 倍），或量化买点（52 周新高放量 / 收窄突破 / 回踩 20 日线）；而且收盘在 50 日线上。</div>
{table(A, actA)}</div>
<div class="card"><h3 style="color:#B26A00">🟡 等买点（VCP 等突破，或 2 个以上系统看好）</h3>
<div class="sub">好股票但今天还不是买点。VCP 要等收盘带量站上突破点才买（高于突破点 5% 不追）。每天看一次，出现买点会自动移到上面。</div>
{table(B, actB)}</div>
<div class="card"><h3 style="color:#C62828">🔴 要小心（名单里的股票出现卖出信号）</h3>
<div class="sub">J Law / 量化名单里的股票收盘跌破 50 日线{f"。共 {len(C_all)} 只，这里显示 RS 最高的 15 只" if len(C_all) > 15 else ""}。</div>
{table(C, actC)}</div>
<div class="card sub">
<b>各标签是什么：</b><span class="ch jl">J Law</span>每日选股的 META 回调 / VCP 突破（就绪 = 可以买，观察 = 快了）
<span class="ch q">量化动量 #</span>2,250 只美股按「一年涨幅 ÷ 波动」排名
<span class="ch ch-lk">Luk</span>Luk 选股名单。K线形态已拿掉（20 年回测没有一种有效）。<br>
数据：J Law {os.path.basename(csv)[:-4]} · Luk {os.path.basename(lj[-1])[:-5] if lj else "—"} · 量化与K线 {date}。规则计算，不是 AI 生成；回测有幸存者偏差，仅供学习，不构成投资建议。
</div></div>"""
open(os.path.join(DATA, "combined.html"), "w", encoding="utf-8").write(TAB)
print(json.dumps(dict(A=[r["t"] for r in A], B=[r["t"] for r in B], C=[r["t"] for r in C], gate=gate, qgate=qgate, jstate=jstate), ensure_ascii=False))
