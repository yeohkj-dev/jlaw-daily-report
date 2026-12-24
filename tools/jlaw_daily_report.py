"""每日报告 —— 一个脚本跑完所有报告，合并成一个多分页的 HTML。

平日（美东周一至周五）：大盘报告 → 每日选股 → 今日新闻 → 业绩与估值 → 本周重大事件（放在今日新闻分页最上面）；每周展望显示最近一个周日的版本
周末（美东周六、周日）：周末新闻 → 业绩与估值 → 本周回顾 → 每周展望；大盘报告和每日选股显示周五的版本
合并到 每日报告/YYYY-MM-DD.html，另存 每日报告/最新报告.html，然后自动用浏览器打开。
顶部显示「数据核对」：新闻、业绩、展望各模块的核对结果；有严重问题时加 --strict 就不更新网站。

用法：python jlaw_daily_report.py ["输出目录"] [--no-open] [--publish 网站目录] [--strict] [--weekend | --weekday]
  输出目录默认是 tools 的上一层
  --publish：另外写一份网站版（index.html + archive/ 历史，保留最近 KEEP_DAYS 天），给 GitHub Pages 用
  --weekend / --weekday：不按今天星期几，强制跑周末版或平日版（测试用）
各个子脚本照样可以单独运行。仅供学习，不构成投资建议。
"""
import datetime as dt
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
import webbrowser

TOOLS = os.path.dirname(os.path.abspath(__file__))
argv = sys.argv[1:]
PUBLISH = argv[argv.index("--publish") + 1] if "--publish" in argv and argv.index("--publish") + 1 < len(argv) else None
args = [a for i, a in enumerate(argv) if not a.startswith("--") and not (i and argv[i - 1] == "--publish")]
OUT_DIR = args[0] if args else os.path.dirname(TOOLS)
OPEN = "--no-open" not in sys.argv
STRICT = "--strict" in sys.argv     # 严重问题时不更新网站，并以错误结束（GitHub 会发邮件通知）
FORCE = "weekend" if "--weekend" in sys.argv else "weekday" if "--weekday" in sys.argv else None
REPORT_DIR = os.path.join(OUT_DIR, "每日报告")
KEEP_DAYS = 30


# 手机 App 图标（2026-12-10 用户要求「手机 App 图标」）：iPhone Safari「分享 → 加入主画面」、Android Chrome「安装应用」。
# 图标和 manifest 是 docs/ 里的固定文件（icon-*.png、apple-touch-icon.png、manifest.webmanifest），用绝对路径，历史报告页也能用。
# 不用 service worker（不缓存），每次打开都是网站最新一份。
APP = "/jlaw-daily-report/"
APP_HEAD = (f'<link rel="manifest" href="{APP}manifest.webmanifest"><link rel="apple-touch-icon" href="{APP}apple-touch-icon.png">'
            f'<link rel="icon" type="image/png" sizes="192x192" href="{APP}icon-192.png"><meta name="theme-color" content="#111827">'
            '<meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-capable" content="yes">'
            '<meta name="apple-mobile-web-app-title" content="Daily Update"><meta name="apple-mobile-web-app-status-bar-style" content="black">')


def publish(page, today):
    """网站版：index.html 是最新一份，archive/ 存每天一份并附目录页。"""
    arch = os.path.join(PUBLISH, "archive")
    os.makedirs(arch, exist_ok=True)
    nav = '<a href="archive/" style="color:#93c5fd;font-size:12px;">历史报告</a>'
    with open(os.path.join(PUBLISH, "index.html"), "w", encoding="utf-8") as f:
        f.write(page.replace("<!--NAV-->", nav))
    q = os.path.join(OUT_DIR, "量化", "data", "量化系统.html")       # 完整量化报告（公开版，没有持仓）
    if os.path.exists(q) and time.time() - os.path.getmtime(q) < 36 * 3600:
        shutil.copyfile(q, os.path.join(PUBLISH, "quant.html"))
    rsj = os.path.join(OUT_DIR, "量化", "data", "rs_rating.json")      # RS Rating 门槛表（TradingView「RS 线」指标用）
    if os.path.exists(rsj) and time.time() - os.path.getmtime(rsj) < 36 * 3600:
        with open(rsj, encoding="utf-8") as fh:
            d = json.load(fh)
        with open(os.path.join(PUBLISH, "rs_table.json"), "w", encoding="utf-8") as fh:
            json.dump({k: d[k] for k in ("date", "n", "formula", "thresholds")}, fh)
    # 历史版不存「业绩与估值」（每天变化不大、体积最大），让仓库不会越来越大
    slim = re.sub(r"<!--EV-START-->.*?<!--EV-END-->", '<div style="max-width:1080px;margin:16px auto;padding:16px;font-size:14px;">'
                  '历史报告不保存这一页，请看<a href="../">最新报告</a>。</div>', page, flags=re.S)
    with open(os.path.join(arch, f"{today}.html"), "w", encoding="utf-8") as f:
        f.write(slim.replace("<!--NAV-->", '<a href="../" style="color:#93c5fd;font-size:12px;">最新报告</a>'))
    days = sorted((x for x in os.listdir(arch) if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.html", x)), reverse=True)
    for old in days[KEEP_DAYS:]:
        os.remove(os.path.join(arch, old))
    items = "".join(f'<li><a href="{d}">{d[:10]}</a></li>' for d in days[:KEEP_DAYS])
    with open(os.path.join(arch, "index.html"), "w", encoding="utf-8") as f:
        f.write('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" '
                'content="width=device-width,initial-scale=1"><title>每日报告 · 历史</title></head>'
                '<body style="font-family:Arial,\'Microsoft YaHei\',sans-serif;max-width:640px;margin:0 auto;padding:16px;'
                'background:#f4f5f7;color:#222;"><h2>每日报告 · 历史</h2><p><a href="../">← 最新报告</a></p>'
                f'<ul style="line-height:1.9;">{items}</ul><p style="color:#888;font-size:12px;">保留最近 {KEEP_DAYS} 份。'
                '仅供学习，不构成投资建议。</p></body></html>')


def run(script, extra=()):
    """运行子脚本，返回 (结果 JSON, 错误信息, 秒数)。子脚本最后一行输出是 JSON。"""
    t0 = time.time()
    try:
        p = subprocess.run([sys.executable, os.path.join(TOOLS, script), OUT_DIR, *extra], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=1800)
    except subprocess.TimeoutExpired:
        return None, "运行超过 30 分钟，已停止", time.time() - t0
    secs = time.time() - t0
    lines = [x for x in p.stdout.strip().splitlines() if x.strip()]
    if p.returncode == 0 and lines:
        try:
            return json.loads(lines[-1]), None, secs
        except json.JSONDecodeError:
            pass
    err = (p.stderr or p.stdout or "没有输出").strip()[-1500:]
    return None, err, secs


def body_of(path):
    with open(path, encoding="utf-8") as f:
        doc = f.read()
    m = re.search(r"<body[^>]*>(.*)</body>", doc, re.S | re.I)
    return m.group(1) if m else doc


def published_panel(key):
    """从网站上一份报告（docs/index.html）取出某个分页的内容。"""
    try:
        with open(os.path.join(PUBLISH or os.path.join(OUT_DIR, "docs"), "index.html"), encoding="utf-8") as f:
            doc = f.read()
    except OSError:
        return None
    m = re.search(rf'<div class="panel[^"]*" id="p-{key}"[^>]*>(.*?)</div>(?:<div class="panel|\s*<script>)', doc, re.S)
    return m.group(1) if m else None


def pos_part(body, pos):
    """「大资金在哪里买卖」（tools/positioning.py）放进大盘报告：信号后面、行业前面（<!--POS--> 的位置）；没有记号就接在最后。"""
    if not pos or not pos.get("fragment"):
        return body
    if "<!--POS-->" in body:
        return body.replace("<!--POS-->", pos["fragment"], 1)
    return body + ('<div style="max-width:960px;margin:0 auto;padding:0 16px 16px;"><div style="background:#fff;border:1px solid #e3e3e3;'
                   'border-radius:8px;padding:4px 18px 14px;font-size:14px;line-height:1.6;">' + pos["fragment"] + "</div></div>")


def theme_part(body, th):
    """「主题动向」小结（tools/theme_radar.py 的 fragment）放进大盘报告：大资金后面、行业前面（接在 <!--POS--> 记号后）；没有记号就接在最后。
    要在 pos_part() 之前调用（pos_part 会把记号换掉）。"""
    if not th or not th.get("fragment"):
        return body
    frag = "<!--THEME-->" + th["fragment"] + "<!--/THEME-->"
    if "<!--POS-->" in body:
        return body.replace("<!--POS-->", "<!--POS-->" + frag, 1)
    return body + ('<div style="max-width:960px;margin:0 auto;padding:0 16px 16px;"><div style="background:#fff;border:1px solid #e3e3e3;'
                   'border-radius:8px;padding:4px 18px 14px;font-size:14px;line-height:1.6;">' + frag + "</div></div>")


def error_box(name, err):
    return (f'<div style="max-width:900px;margin:16px auto;padding:16px;background:#FDECEA;border-left:6px solid #C62828;'
            f'border-radius:6px;font-size:14px;"><b>{name}运行失败</b><pre style="white-space:pre-wrap;font-size:12px;'
            f'color:#555;margin:8px 0 0;">{html.escape(err or "")}</pre></div>')


def latest_file(folder, pattern=r"\d{4}-\d{2}-\d{2}\.html$"):
    d = os.path.join(OUT_DIR, folder)
    if not os.path.isdir(d):
        return None
    files = sorted(f for f in os.listdir(d) if re.match(pattern, f))
    return os.path.join(d, files[-1]) if files else None


MY_TZ = dt.timezone(dt.timedelta(hours=8))          # 马来西亚 / 新加坡时间
RISK_URL = os.environ.get("RISK_URL", "https://yeohkj-dev.github.io/risk-calculator/")   # 用户自己的仓位风险计算器
RISK_LIGHT = {"🟢": ("green", "绿灯", "0.5%"), "🟡": ("yellow", "黄灯", "0.35%"), "🔴": ("red", "红灯", "0.25%")}


def risk_tab(state):
    """「风险计算」分页：嵌入仓位风险计算器，按今天的大盘状态预选灯号。数值只存在用户自己的浏览器里。"""
    light = RISK_LIGHT.get(state[:1])
    url = RISK_URL + (f"?light={light[0]}" if light else "")
    head = (f"今天大盘：<b>{html.escape(state)}</b> → 计算器已预选 <b>{light[1]}</b>（每笔风险 {light[2]}），可以在下面改。"
            if light else "今天的大盘状态未知，请在计算器里自己选灯号。")
    body = (f'<div style="max-width:1080px;margin:12px auto 0;padding:8px 16px;font-size:13px;color:#444;line-height:1.6;">{head} '
            f'账户金额等数值只存在你自己的浏览器里，不会上传。'
            f'<a href="{html.escape(url)}" target="_blank" rel="noopener" style="color:#1565C0;">在新分页打开 ↗</a></div>'
            f'<iframe id="riskfr" src="{html.escape(url)}" title="仓位风险计算器" '
            f'style="display:block;width:100%;max-width:1080px;margin:0 auto;border:0;height:1500px;background:transparent;"></iframe>'
            '<script>(function(){var f=document.getElementById("riskfr");function fit(){try{var h=Math.ceil(f.contentDocument.body.getBoundingClientRect().height);'
            'if(h>200&&Math.abs(h+40-f.offsetHeight)>4)f.style.height=(h+40)+"px";}catch(e){}}f.addEventListener("load",fit);setInterval(fit,1500);})();</script>')
    return ("risk", "风险计算", f"{light[1]} {light[2]}" if light else "仓位计算器", body)
# 4 大类分页（顺序 = 显示顺序；每类第一个是默认小分页）
GROUPS = [("today", "今天怎么做", ["combo", "paper", "brief", "risk"]),
          ("mkt", "大盘", ["mkt", "wk"]),
          ("pick", "选股", ["scr", "theme", "luk"]),
          ("news", "新闻·业绩", ["news", "ev"]),
          ("bt", "回测", ["bt", "quant"])]          # 2026-12 改版：量化系统搬到「回测」（它的灯照样进最终灯号）
QUANT = os.path.join(OUT_DIR, "量化", "data")      # 量化/run.py 的输出（GitHub 上由 daily.yml 在本程序之前运行）


FINAL = {}          # 最终灯号（综合名单算的：量化红绿灯和 J Law 大盘灯取较严的）；combined_tab() 填
LIGHTS = {"进攻": ("#2E7D32", "🟢 绿灯", "可以正常买（每笔最多亏账户 1%）"), "谨慎": ("#B26A00", "🟡 黄灯", "少买、半仓（每笔最多亏账户 0.5%）"),
          "现金": ("#C62828", "🔴 红灯", "今天不买新股票，只观察")}


def final_light(state):
    """页头的「今天最终灯号」。综合名单没算出来时，退回只显示 J Law 大盘状态。"""
    if FINAL.get("gate") in LIGHTS:
        fg, name, todo = LIGHTS[FINAL["gate"]]
        q = LIGHTS.get(FINAL.get("qgate"), ("", "未知", ""))[1]
        return (f'<div class="fl" style="border-left-color:{fg};"><span class="fl-k">今天最终灯号</span>'
                f'<b class="fl-v" style="background:{fg};">{name}</b><span class="fl-t">{todo}</span>'
                f'<span class="fl-s">量化 {q} + J Law {html.escape(FINAL.get("jstate") or "未知")} → 取较严的 · 各分页里的灯只是分项</span></div>')
    fg = {"🔴": "#C62828", "🟡": "#B26A00", "🟢": "#2E7D32"}.get(state[:1], "#555")
    return (f'<div class="fl" style="border-left-color:{fg};"><span class="fl-k">J Law 大盘状态</span>'
            f'<b class="fl-v" style="background:{fg};">{html.escape(state)}</b><span class="fl-s">综合灯号这次没算出来，先看这个</span></div>')


def with_final(body, what):
    """分项的灯和最终灯号不同的时候，在那个分页最上面提醒（避免一页说买、一页说不买）。"""
    body = re.sub(r"<!--FL-->.*?<!--/FL-->", "", body, flags=re.S)
    g, q = FINAL.get("gate"), FINAL.get("qgate")
    if g not in LIGHTS or g == q:
        return body
    fg, name, todo = LIGHTS[g]
    return (f'<!--FL--><div style="max-width:820px;margin:12px auto 0;padding:0 16px;"><div style="background:#fff;border:2px solid {fg};border-radius:10px;'
            f'padding:10px 14px;font-size:14px;line-height:1.6;"><b style="color:{fg};">今天最终灯号是 {name}：{todo}。</b><br>'
            f'{what}自己是 {LIGHTS[q][1] if q in LIGHTS else "未知"}，但 J Law 大盘灯（{html.escape(FINAL.get("jstate") or "")}）更严，两个取较严的。'
            f'下面的内容只当分项参考。</div></div><!--/FL-->') + body


def kpi_tiles(res, state):
    """每个分页最上面的重点数字（2026-12 改版）。只用这次真的算出来的数字；没有就不放（周末沿用的分页不放旧数字）。
    每一格都写「跟什么比」。回传 {分页 key: html}。"""
    def tile(k, v, n="", cls=""):
        return f'<div class="kp"><div class="k">{k}</div><div class="v {cls}">{v}</div><div class="n">{n}</div></div>'

    def pc(x, d=1):
        return ("▲ " if x > 0 else "▼ " if x < 0 else "") + f"{x:+.{d}f}%", ("up" if x > 0 else "down" if x < 0 else "")
    mkt, scr, luk, th, paper, brief, news, we, ev, wk = (res.get(k) or {} for k in ("mkt", "scr", "luk", "theme", "paper", "brief", "news", "we", "ev", "wk"))
    T = {}
    spy = mkt.get("spy")
    if spy:
        d = (spy["close"] / spy["sma200"] - 1) * 100
        T["spy200"] = tile("SPY 对 200 天线", *pc(d)[:1], f'{spy["close"]:.2f} / {spy["sma200"]:.2f} · {"线上" if d > 0 else "线下：A0 不开新仓"}', pc(d)[1])
        T["spy"] = tile("标普 SPY 昨晚", pc(spy["chg"])[0], f'收 {spy["close"]:.2f}，比前一天收盘', pc(spy["chg"])[1])
        T["qqq"] = tile("纳指 QQQ 昨晚", pc(mkt["qqq"]["chg"])[0], f'收 {mkt["qqq"]["close"]:.2f}，比前一天收盘', pc(mkt["qqq"]["chg"])[1])
    if mkt.get("above50") is not None:
        b = mkt["above50"]
        T["breadth"] = tile("站上 50 天线的大型股", f"{b:.0f}%", "低于 40% 红 · 低于 50% 黄", "down" if b < 40 else "warn" if b < 50 else "up")
        T["state"] = tile("大盘状态", html.escape(state), f'红色信号 {len(mkt.get("red") or [])} 个 · 黄色 {len(mkt.get("yellow") or [])} 个')
        T["stage2"] = tile("Stage 2 股票数", f'{mkt.get("stage2", 0)}', "越多市况越好；熊市只有几十只")
    if mkt.get("fear") is not None:
        f = mkt["fear"]
        T["fear"] = tile("恐惧贪婪（CNN）", f"{f}", ("极度恐惧" if f < 25 else "恐惧" if f < 45 else "中性" if f <= 55 else "贪婪" if f <= 75 else "极度贪婪") + (f' · VIX {mkt["vix"]}' if mkt.get("vix") else ""))
    try:
        with open(os.path.join(OUT_DIR, "模拟交易", "state.json"), encoding="utf-8") as fh:
            st = json.load(fh)
        if paper:
            b = (st.get("bench_ret") or {}).get("QQQM")
            T["paper"] = tile("模拟账户", pc(st["ret"] * 100)[0], f'${st["equity"]:,.2f}' + (f" · 全拿 QQQM {b * 100:+.1f}%" if b is not None else ""), pc(st["ret"] * 100)[1])
    except (OSError, ValueError, KeyError):
        pass
    if scr:
        T["a0"] = tile("A0 回测最佳", f'{len(scr.get("best") or [])} 只', "META 就绪 + RS ≥ 90")
        T["meta"] = tile("META 回调就绪", f'{len(scr.get("meta_ready") or [])}{"+" if len(scr.get("meta_ready") or []) >= 10 else ""} 只', "动能后低量回调到支撑")
        T["vcp"] = tile("VCP 就绪", f'{len(scr.get("vcp_ready") or [])}{"+" if len(scr.get("vcp_ready") or []) >= 10 else ""} 只', "快到突破点，等带量突破")
        T["univ"] = tile("股票池", f'{scr.get("universe", 0)} 只', "第二阶段 + 日均成交额 ≥ 1 亿美元")
    if luk.get("totals"):
        t = luk["totals"]
        T["l1"] = tile("Strong Day 当日强势", f'{t.get("strong", 0)} 只', "符合条件的总数")
        T["l2"] = tile("Gappers 跳空", f'{t.get("gap", 0)} 只', "开盘跳空 ≥ 3%")
        T["l3"] = tile("Leaders 领导股", f'{t.get("leader", 0)} 只', "取 1 个月涨幅最高的 50 只")
    if we.get("spy_week") is not None:
        T["wkspy"] = tile("本周 SPY", pc(we["spy_week"])[0], "比上周五收盘", pc(we["spy_week"])[1])
    if news.get("stories") is not None:
        T["stories"] = tile("今天的新闻", f'{news["stories"]} 条', "只显示原标题和来源")
    if ev.get("recent") is not None:
        T["ev"] = tile("最近 14 天公布业绩", f'{len(ev["recent"])} 家', "各板块前 10 大公司里")
    if wk.get("verdict"):
        T["wk"] = tile("下周方向", html.escape(wk["verdict"]), f'9 个因素合计 {wk["total"]:+d} 分')
    lay = {"combo": ["spy200", "breadth", "fear", "paper"], "brief": ["spy", "qqq", "fear", "spy200"], "mkt": ["state", "spy200", "breadth", "fear"],
           "scr": ["a0", "meta", "vcp", "univ"], "luk": ["l1", "l2", "l3"], "news": ["wkspy", "stories"], "ev": ["ev"], "wk": ["wk", "spy200", "breadth", "fear"]}
    out = {}
    for k, keys in lay.items():
        got = [T[x] for x in keys if x in T]
        if len(got) >= 2 or (got and k in ("ev",)):
            out[k] = '<!--KP--><div class="kpis">' + "".join(got) + "</div><!--/KP-->"
    return out


def tidy(body):
    """2026-12 改版（C3）：每天都一样的长说明收起来，让当天的数据排前面。
    规则：小灰字（11–12px、#777/#888/#666）的 <p>，或卡片最下面的灰底说明栏，纯文字超过 90 字 → 包进 <details class="fold">。
    已经在 fold 里的、沿用上一份已经处理过的（有 data-tidy 记号）不重复包。"""
    if not body or "data-tidy" in body:
        return body

    def length(x):
        return len(re.sub(r"<[^>]+>|\s+", "", x))

    def p_one(m):
        if length(m.group(0)) < 90:
            return m.group(0)
        txt = re.sub(r"<[^>]+>", "", m.group(2)).strip()
        head = "数据核对和说明" if txt.startswith("数据核对") else "说明：这些数字怎么算、怎么看"
        return f'<details class="fold" data-tidy="1"><summary>{head}</summary>{m.group(0)}</details>'
    body = re.sub(r'(<p style="[^"]*font-size:1[12]px;color:#(?:777|888|666)[^"]*">)((?:(?!</?p\b|<table|<details|<div).)*?)</p>', p_one, body, flags=re.S)

    def d_one(m):
        if length(m.group(0)) < 90:
            return m.group(0)
        return f'<details class="fold" data-tidy="1" style="margin:10px 12px 12px;"><summary>规则和说明（每天一样）</summary>{m.group(0)}</details>'
    body = re.sub(r'<div style="padding:12px 18px;background:#fafafa;border-top:1px solid #eee;font-size:11px;color:#888;line-height:1\.5;">(?:(?!<div|</div>).)*</div>', d_one, body, flags=re.S)
    return body


GMT8 = dt.timezone(dt.timedelta(hours=8))
DONE_AT = {}       # 每个模块跑完（= 取得数据）的时间


def asof_pill(label, got):
    t = f" · 取得 {got.astimezone(GMT8):%m-%d %H:%M}（GMT+8）" if got else ""
    return f'<div class="asof" title="数据日期：这一段用的是哪一天的数据；取得：网站抓数据的时间">数据：{html.escape(label)}{t}</div>'


def stamp(body, label, got=None, overrides=None):
    """每个分页最上面、每段标题（h3）下面加「数据：… · 取得：…」。overrides = {标题开头文字: 标签 或 (标签, 取得时间)}。
    沿用上一份的分页（周末、失败时）原本就有日期标签，保留原样。"""
    if not body or 'class="asof"' in body or not label:
        return body
    overrides = overrides or {}

    def one(m):
        title = re.sub(r"<[^>]+>", "", m.group(0))
        title = re.sub(r"^[^\w（(]+", "", title).strip()
        lab, g = label, got
        for k, v in overrides.items():
            if title.startswith(k) or k in title[:len(k) + 6]:
                lab, g = (v if isinstance(v, tuple) else (v, got))
                break
        return m.group(0) + asof_pill(lab, g)
    body = re.sub(r"<h3\b[^>]*>.*?</h3>", one, body, flags=re.S)
    return f'<div class="asof-top">{asof_pill(label, got)}</div>' + body


def quant_tab():
    """「量化系统」分页：市场状态分、个股交易开关、今天的买点；完整报告在 docs/quant.html。"""
    f = os.path.join(QUANT, "tab.html")
    if os.path.exists(f) and time.time() - os.path.getmtime(f) < 36 * 3600:
        with open(os.path.join(QUANT, "summary.json"), encoding="utf-8") as fh:
            s = json.load(fh)
        with open(f, encoding="utf-8") as fh:
            return ("quant", "量化系统", f"{s['score']:.0f} 分 · {s['gate']}", fh.read())
    old = published_panel("quant")
    if old:
        if "这次没有更新" not in old:
            old = note("量化系统这次没有更新（数据下载或计算失败），这是上一份。") + old
        return ("quant", "量化系统", "上一份", old)
    return ("quant", "量化系统", "失败", error_box("量化系统", "还没有结果"))


def combined_tab():
    """「综合名单」分页：量化红绿灯 + J Law + Luk + 回测有效的K线形态（量化/combined.py）。
    要在每日选股、Luk 选股跑完之后才运行，才会用到当天的名单。量化数据超过 36 小时就不跑，改用上一份。"""
    res_json = os.path.join(QUANT, "results.json")
    if os.path.exists(res_json) and time.time() - os.path.getmtime(res_json) < 36 * 3600:
        try:
            p = subprocess.run([sys.executable, os.path.join(OUT_DIR, "量化", "combined.py")], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=600, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
            lines = [x for x in p.stdout.strip().splitlines() if x.strip()]
            if p.returncode == 0 and lines:
                s = json.loads(lines[-1])
                FINAL.update(gate=s["gate"], qgate=s.get("qgate"), jstate=s.get("jstate"))
                with open(os.path.join(QUANT, "combined.html"), encoding="utf-8") as fh:
                    return ("combo", "综合名单", (f"买点 {len(s['A'])} · 红灯先观察" if s["gate"] == "现金" else f"可买 {len(s['A'])} · 等 {len(s['B'])}"), fh.read())
            print("综合名单失败：", (p.stderr or p.stdout)[-800:], flush=True)
        except (subprocess.TimeoutExpired, ValueError, OSError) as e:
            print("综合名单失败：", e, flush=True)
    old = published_panel("combo")
    if old:
        if "这次没有更新" not in old:
            old = note("综合名单这次没有更新（量化数据或计算失败），这是上一份。") + old
        return ("combo", "综合名单", "上一份", old)
    return ("combo", "综合名单", "失败", error_box("综合名单", "还没有结果"))


def theme_tab(th, weekend):
    """「主题雷达」分页（tools/theme_radar.py）：哪些主题 ETF 在走 / 刚转强 / 转弱 + 可复查的股票。周末或失败时沿用网站上一份。"""
    if th and th.get("html"):
        return ("theme", "主题雷达", th["sub"], body_of(th["html"]))
    old = published_panel("theme")
    if old:
        if not weekend and "这次没有更新" not in old:
            old = note("主题雷达这次没有更新（数据下载或计算失败），这是上一份。") + old
        return ("theme", "主题雷达", "上一份", old)
    return ("theme", "主题雷达", "没有", error_box("主题雷达", "还没有结果"))


def quant_checks():
    try:
        with open(os.path.join(QUANT, "checks.json"), encoding="utf-8") as fh:
            return [dict(c, module="量化", critical=False) for c in json.load(fh)]   # 量化出问题不阻止整份报告发布
    except (OSError, ValueError):
        return []


WEEK_ZH = "一二三四五六日"


def next_run(now):
    """下一次排程（与 .github/relay.py 的 SCHEDULE 一致）：UTC 周一至五 22:35（马来西亚周二至六 06:35）平日版、
    周日 23:35（周一 07:35）周末版。这次是提早跑的（例如 GitHub 后备排程 05:43 就跑了），3 小时内的那一次排程会被跳过，
    所以「下次」要从 3 小时后开始找，免得页头写着几十分钟后又要更新（用户 2026-12-04 发现）。"""
    after = now + dt.timedelta(hours=3)
    for i in range(9):
        d = (now + dt.timedelta(days=i)).date()
        hm = (22, 35) if d.weekday() <= 4 else (23, 35) if d.weekday() == 6 else None
        if hm:
            t = dt.datetime(d.year, d.month, d.day, *hm, tzinfo=dt.timezone.utc)
            if t > after:
                return t
    return None


def update_html(now):
    """页头：这次几点更新、下次几点更新、更新时间表。"""
    gen = now.astimezone(MY_TZ)
    nxt = next_run(now)
    n8 = nxt.astimezone(MY_TZ) if nxt else None
    nxt_txt = f"{n8:%m-%d} 周{WEEK_ZH[n8.weekday()]} {n8:%H:%M}" if n8 else "—"
    stale = int((nxt + dt.timedelta(hours=3)).timestamp() * 1000) if nxt else 0
    return (f'<span class="meta" id="upd" data-gen="{int(now.timestamp() * 1000)}" data-stale="{stale}">'
            f'🕒 更新于 <b style="color:#fff;">{gen:%m-%d %H:%M}</b>（GMT+8）<span id="ago"></span>'
            f' · 下次 <b style="color:#fff;">{nxt_txt}</b></span>'
            '<details class="chk"><summary style="color:#555;">更新时间表</summary><ul>'
            '<li>📅 <b>平日版</b>：每周二至周六早上 <b>06:35</b>（GMT+8），即美股周一至周五收盘后约 1.5 小时。'
            '包含早报、大盘报告、每日选股、Luk 选股、今日新闻、业绩与估值、本周重大事件。</li>'
            '<li>📅 <b>周末版</b>：每周一早上 <b>07:35</b>（GMT+8），即美东周日晚上。'
            '包含周末新闻、本周回顾、业绩与估值、每周展望。</li>'
            '<li>⏳ 由「接力定时器」准时启动（GitHub 自己的排程常晚好几小时，只当后备），跑完约需 5–10 分钟。'
            'GitHub 后备排程有时会比预定时间早一点跑，那天就不会再跑一次。</li>'
            '<li>⚠ 数据核对有严重问题时，网站不会更新，会继续显示上一份报告。若超过下次更新时间 3 小时还没更新，页头会出现提示。</li>'
            '</ul></details>')


def note(text):
    return f'<div style="max-width:1080px;margin:12px auto 0;padding:8px 16px;font-size:12px;color:#555;">{html.escape(text)}</div>'


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    os.makedirs(REPORT_DIR, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc)
    rs_checks, rso = [], None
    try:            # RS Rating（tools/rs_rating.py）：要在每日选股、Luk、综合名单之前算好，它们会读
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import rs_rating
        rso = rs_rating.compute(OUT_DIR)
        rs_checks = rso["checks"]
        print(f"RS Rating：{rso['date']} 共 {rso['n']} 只", flush=True)
    except Exception as e:
        rs_checks = [dict(name="RS Rating", ok=False, detail=f"今天计算失败（{e}），各名单沿用上一次的排名并显示提示", critical=False)]
    et = now.astimezone(dt.timezone(dt.timedelta(hours=-5)))
    weekend = FORCE == "weekend" or (FORCE is None and et.weekday() in (5, 6))
    news_mode = ["--mode", "weekend" if weekend else "daily"]
    steps = ([] if weekend else [("mkt", "大盘报告", "market_regime.py", ()), ("scr", "每日选股", "jlaw_daily_screen.py", ()),
                            ("luk", "Luk 选股", "luk_screens.py", ()), ("pos", "资金持仓", "positioning.py", ()), ("theme", "主题雷达", "theme_radar.py", ())]) + [
        ("paper", "模拟交易", "paper_trade.py", ()),          # 要在早报之前（早报 Telegram 读它的结果）
        ("news", "周末新闻" if weekend else "今日新闻", "news_digest.py", news_mode),
        ("ev", "业绩与估值", "earnings_valuation.py", ()),
        ("eopt", "财报期权", "earnings_options.py", ()),
        ("we", "本周回顾" if weekend else "本周重大事件", "weekly_events.py", news_mode)] + ([("wk", "每周展望", "weekly_outlook.py", ()), ("wbrief", "周末版早报", "weekend_brief.py", ("--force",) if FORCE == "weekend" else ())] if weekend else
                                                                                      [("brief", "早报", "morning_brief.py", ())])
    res, errs = {}, {}
    for i, (key, label, script, extra) in enumerate(steps, 1):
        print(f"{i}/{len(steps)} {label} 运行中……", flush=True)
        r, e, secs = run(script, extra)
        res[key], errs[key] = r, e
        DONE_AT[key] = dt.datetime.now(dt.timezone.utc)
        print(f"    {'完成' if r else '失败'}（{secs:.0f} 秒）", flush=True)

    tabs = []          # (id, 标题, 小字, 内容)
    mkt, scr = res.get("mkt"), res.get("scr")
    if weekend:
        state, mkt_date = "未知", "—"
        hist = os.path.join(OUT_DIR, "大盘报告", "大盘历史.csv")
        if os.path.exists(hist):
            with open(hist, encoding="utf-8-sig") as fh:
                rows = fh.read().strip().splitlines()
            if len(rows) > 1:
                mkt_date, state = rows[-1].split(",")[:2]
        for key, label, folder in (("mkt", "大盘报告", "大盘报告"), ("scr", "每日选股", "每日选股"), ("luk", "Luk 选股", "Luk选股")):
            f = latest_file(folder)
            old = published_panel(key) if not f else None      # GitHub 上没有这些 HTML，沿用网站上一份的内容
            day = os.path.basename(f)[:10] if f else mkt_date
            if f or old:
                body = old or body_of(f)
                if "周末不重跑" not in body:
                    body = note(f"这一页是 {day} 的{label}，周末不重跑，下个交易日更新。") + body
                tabs.append((key, label, f"{day[5:]} 版", body))
            else:
                tabs.append((key, label, "没有", error_box(label, "还没有报告")))
    else:
        state = mkt["state"] if mkt else (scr or {}).get("market_state", "未知")
        mkt_date = mkt["date"] if mkt else "—"
        n_ready = (len(scr["meta_ready"]), len(scr["vcp_ready"])) if scr else None
        tabs.append(("mkt", "大盘报告", html.escape(state) + (f" · 恐贪 {mkt['fear']}" if mkt and mkt.get("fear") is not None else ""), pos_part(theme_part(body_of(mkt["html"]), res.get("theme")), res.get("pos")) if mkt else error_box("大盘报告", errs["mkt"])))
        tabs.append(("scr", "每日选股", f"META {n_ready[0]} · VCP {n_ready[1]}" if n_ready else "失败",
                     body_of(scr["html"]) if scr else error_box("每日选股", errs["scr"])))
        luk = res.get("luk")
        tabs.append(("luk", "Luk 选股", f"强势 {luk['totals']['strong']} · 跳空 {luk['totals']['gap']}" if luk else "失败",
                     body_of(luk["html"]) if luk else error_box("Luk 选股", errs["luk"])))
    news, we = res.get("news"), res.get("we")
    we_body = body_of(we["html"]) if we else error_box("本周重大事件", errs["we"])
    tabs.append(("news", "周末新闻" if weekend else "今日新闻",
                 (f"本周 SPY {we['spy_week']:+.1f}% · " if we and we.get("spy_week") is not None else "")
                 + (f"{news['stories']} 条新闻" if news else "新闻失败"),
                 # 平日：今天的新闻排前面，本周累计在后面（2026-12 改版 C9）；周末：本周回顾排前面
                 (we_body + (body_of(news["html"]) if news else error_box("新闻", errs["news"]))) if weekend else
                 ((body_of(news["html"]) if news else error_box("新闻", errs["news"])) + we_body)))
    ev = res.get("ev")
    # 业绩与估值有严重问题（例如 Yahoo 一时只取到不到 70% 公司）时，不要因为这一页挡住整个网站：
    # 这一页沿用网站上一份，并把它的严重问题降成提醒（2026-11-17 22:30 那次就是因为「公司数据」整个网站没更新）
    ev_bad = ev and any(not c["ok"] and c.get("critical") for c in ev.get("checks") or [])
    old_ev = published_panel("ev") if ev_bad else None
    if ev_bad:
        for c in ev["checks"]:
            if not c["ok"] and c.get("critical"):
                c["critical"] = False
                c["detail"] += "（这一页沿用上一份）" if old_ev else "（这一页照样显示今天取到的部分）"
    if old_ev:
        m = re.search(r"<!--EV-START-->.*?<!--EV-END-->", old_ev, re.S)
        ev_body = note("业绩与估值这次取不到足够的公司数据（Yahoo 一时限制），这一页是上一份；下次更新会恢复。") + (m.group(0) if m else old_ev)
        ev_sub = "上一份"
    else:
        ev_body = ("<!--EV-START-->" + body_of(ev["html"]) + "<!--EV-END-->") if ev else error_box("业绩与估值", errs["ev"])
        ev_sub = f"最近公布 {len(ev['recent'])} 家" if ev else "失败"
    tabs.append(("ev", "业绩与估值", ev_sub, ((res.get("eopt") or {}).get("fragment") or "") + ev_body))
    wk = res.get("wk")
    if wk:
        tabs.append(("wk", "每周展望", f"{wk['verdict']}（{wk['total']:+d}）", body_of(wk["html"])))
    elif weekend:
        tabs.append(("wk", "每周展望", "失败", error_box("每周展望", errs.get("wk"))))
    else:
        f = latest_file("每周展望")
        if f:
            with open(f[:-5] + ".json", encoding="utf-8") as fh:
                v = json.load(fh)
            tabs.append(("wk", "每周展望", f"{v.get('verdict', '')} · {os.path.basename(f)[5:10]} 版",
                         note(f"每周展望在每个周日晚上（美东）更新，这是 {os.path.basename(f)[:10]} 的版本。") + body_of(f)))

    tabs.append(combined_tab())
    pt = res.get("paper")
    if pt:
        tabs.append(("paper", "模拟交易", pt["sub"], body_of(pt["html"])))
    else:
        old = published_panel("paper")
        tabs.append(("paper", "模拟交易", "上一份" if old else "失败", (note("模拟交易这次没有更新，这是上一份。") + old) if old else error_box("模拟交易", errs.get("paper"))))
    tabs.append(theme_tab(res.get("theme"), weekend))
    qk, qt, qs, qb = quant_tab()
    tabs.append((qk, qt, qs, with_final(qb, "量化系统")))
    tabs.append(risk_tab(state))
    try:
        import backtest_tab
        bt_sub, bt_body = backtest_tab.build(OUT_DIR)
        tabs.append(("bt", "回测总览", bt_sub, bt_body))
    except Exception as e:                                  # 这一页出错不影响其他分页
        print("回测分页失败：", e, flush=True)
        tabs.append(("bt", "回测总览", "失败", error_box("回测总览", str(e))))

    # ---- 早报：放在第一个分页（周末沿用最近一个交易日的）----
    brief, wbrief = res.get("brief"), res.get("wbrief")
    if weekend and wbrief and wbrief.get("html"):
        # 周末：换成周末版（周末新闻、周日晚期货、上周回顾、下周要看什么）
        tabs.insert(0, ("brief", "早报", f"周末版 · 周一 {wbrief['next_monday'][5:]}", body_of(wbrief["html"])))
    elif brief:
        tabs.insert(0, ("brief", "早报", f"标普 {brief['spy']:+.1f}% · 纳指 {brief['qqq']:+.1f}%" if brief.get("spy") is not None else "昨晚美股",
                        body_of(brief["html"])))
    elif not weekend:
        tabs.insert(0, ("brief", "早报", "失败", error_box("早报", errs.get("brief"))))
    else:
        f = latest_file("早报")
        old = published_panel("brief") if not f else None
        if f or old:
            day = os.path.basename(f)[:10] if f else ""
            tabs.insert(0, ("brief", "早报", f"{day[5:]} 版" if day else "上一个交易日",
                            (note(f"这是上一个交易日（{day}）的早报，周末不更新。") if day else "") + (old or body_of(f))))

    # ---- 数据核对汇总 ----
    checks = [dict(c, module=lab) for key, lab in (("brief", "早报"), ("wbrief", "周末版"), ("mkt", "大盘"), ("scr", "每日选股"), ("luk", "Luk 选股"), ("theme", "主题雷达"), ("news", "新闻"), ("we", "本周事件"), ("ev", "业绩估值"), ("pos", "资金持仓"), ("eopt", "财报期权"), ("paper", "模拟交易"), ("wk", "每周展望"))
              for c in ((res.get(key) or {}).get("checks") or [])] + quant_checks() + [dict(c, module="RS Rating") for c in rs_checks]
    crit = [c for c in checks if not c["ok"] and c.get("critical")]
    warn = [c for c in checks if not c["ok"] and not c.get("critical")]
    failed = [lab for key, lab, _, _ in steps if not res.get(key)]
    color = {"🔴": "#C62828", "🟡": "#B26A00", "🟢": "#2E7D32"}.get(state[:1], "#555")
    chk_color = "#C62828" if crit else "#B26A00" if (warn or failed) else "#2E7D32"
    chk_txt = (f"✘ 数据核对：{len(crit)} 项严重问题" if crit else
               f"⚠ 数据核对：{len(warn) + len(failed)} 项提醒" if (warn or failed) else "✔ 数据核对通过")
    chk_items = ("".join(f"<li>{'✘' if c.get('critical') else '⚠'} [{html.escape(c['module'])}] {html.escape(c['name'])}："
                         f"{html.escape(c['detail'])}</li>" for c in crit + warn)
                 + "".join(f"<li>⚠ {html.escape(x)} 运行失败</li>" for x in failed))
    ok_items = "".join(f"<li>✔ [{html.escape(c['module'])}] {html.escape(c['name'])}：{html.escape(c['detail'])}</li>"
                       for c in checks if c["ok"])
    chk_html = (f'<details class="chk"><summary style="color:{chk_color};">{chk_txt}</summary>'
                f'<ul>{chk_items}{ok_items}</ul></details>')

    # 分页分成 4 大类，每类下面有小分页；面板本身仍是平的 p-<key>（published_panel 靠这个取上一份）
    by_key = {k: (t, sub) for k, t, sub, _ in tabs}
    groups = [(g, name, [k for k in keys if k in by_key]) for g, name, keys in GROUPS]
    groups = [x for x in groups if x[2]]
    first = groups[0][2][0]
    btns = "".join(f'<button class="tab" role="tab" id="g-{g}" data-first="{keys[0]}" aria-selected="{"true" if i == 0 else "false"}">'
                   f'{html.escape(name)}<small>{by_key[keys[0]][1]}</small></button>' for i, (g, name, keys) in enumerate(groups))
    subs = "".join(f'<div class="subs{" on" if i == 0 else ""}{" one" if len(keys) == 1 else ""}" id="s-{g}">' + "".join(
                   f'<button class="stab" id="t-{k}" data-group="{g}" aria-controls="p-{k}" aria-selected="{"true" if k == first else "false"}">'
                   f'{html.escape(by_key[k][0])}<small>{by_key[k][1]}</small></button>' for k in keys) + "</div>"
                   for i, (g, name, keys) in enumerate(groups))
    # ---- 每段的数据日期（用户 2026-11-24 要求：每段都写明数据是哪天的、什么时候取得）----
    def g(k):
        return DONE_AT.get(k)
    qsum = {}
    try:
        with open(os.path.join(QUANT, "summary.json"), encoding="utf-8") as fh:
            qsum = json.load(fh)
        qgot = dt.datetime.fromtimestamp(os.path.getmtime(os.path.join(QUANT, "summary.json")), dt.timezone.utc)
    except (OSError, ValueError):
        qgot = None
    th, pos_, news_, we_, eopt_, brief_ = (res.get(k) or {} for k in ("theme", "pos", "news", "we", "eopt", "brief"))
    mk = mkt or {}
    close = f"美股收盘 {mk.get('date') or mkt_date}"
    labels = {
        "brief": (f"美股收盘 {brief_.get('date')}" if brief_.get("date") else None, g("brief") or g("wbrief"), {}),
        "mkt": (close, g("mkt"), dict(mk.get("asof") or {}, **{"大资金在哪里买卖": (pos_.get("asof") or close, g("pos")),
                                                              "主题动向": (f"美股收盘 {th['date']}" if th.get("date") else close, g("theme"))})),
        "scr": (f"美股收盘 {(scr or {}).get('data_date') or mkt_date}", g("scr"),
                {"9 · RS Rating": f"RS 排名用 {rso['date']} 收盘" if rso else close}),
        "luk": (f"TradingView 选股器 · {close}", g("luk"), {}),
        "theme": (f"美股收盘 {th['date']}" if th.get("date") else None, g("theme"), {}),
        "news": (f"新闻 {news_.get('window')}" if news_.get("window") else None, g("news"),
                 {"一眼看懂": ("本周新闻 + 行情", g("we")), "本周走势": (f"本周 {we_.get('monday', '')} 起 · {close}", g("we")),
                  "经济数据": ("Forex Factory 日历；实际值 BLS / TradingView", g("we")), "大公司财报": ("本周财报日历", g("we")),
                  "本周最重大的新闻": ("本周之前几天的新闻", g("we")), "下周看点": ("下周日历", g("we"))}),
        "ev": (f"各公司最新一季财报（公布日见表）· 股价 {close}", g("ev"),
               {"财报前的期权": ("Yahoo 期权链（最近收盘的未平仓量、报价）", g("eopt"))}),
        "wk": ((f"每周展望 {os.path.basename(latest_file('每周展望'))[:10]} 版（每周日美东晚上更新）" if latest_file("每周展望") else "每周展望（每周日美东晚上更新）"),
               g("wk") or (dt.datetime.fromtimestamp(os.path.getmtime(latest_file("每周展望")), dt.timezone.utc) if latest_file("每周展望") else None), {}),
        "paper": (f"美股收盘 {(res.get('paper') or {}).get('date')}" if (res.get("paper") or {}).get("date") else None, g("paper"), {}),
        "combo": (f"美股收盘 {qsum.get('date')}" if qsum.get("date") else None, qgot, {}),
        "quant": (f"美股收盘 {qsum.get('date')}" if qsum.get("date") else None, qgot, {}),
        "bt": ("各回测最后一次跑的日期写在表里；量化、模拟交易两行每天重算", dt.datetime.now(dt.timezone.utc), {}),
    }
    tabs = [(k, t, sub, stamp(body, *labels[k]) if k in labels else body) for k, t, sub, body in tabs]
    kp = kpi_tiles(res, state)
    tabs = [(k, t, sub, kp.get(k, "") + tidy(re.sub(r"<!--KP-->.*?<!--/KP-->", "", body, flags=re.S))) for k, t, sub, body in tabs]
    panels = "".join(f'<div class="panel{" on" if k == first else ""}" id="p-{k}" role="tabpanel" aria-labelledby="t-{k}">{body}</div>'
                     for k, _, _, body in tabs)
    today = et.date()
    # 标题写「美股哪一天收盘」：在马来西亚早上看，美股交易日是前一天，只写日期会以为没更新（用户 2026-12-04）
    try:
        md = dt.date.fromisoformat(mkt_date)
        us_txt = f"美股 {md:%m-%d}（周{WEEK_ZH[md.weekday()]}）收盘"
    except (TypeError, ValueError):
        us_txt = f"美股 {today:%m-%d}"
    with open(os.path.join(TOOLS, "site.css"), encoding="utf-8") as fh:
        SITE_CSS = fh.read()
    with open(os.path.join(TOOLS, "site.js"), encoding="utf-8") as fh:
        SITE_JS = fh.read()
    page = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>每日报告 · {us_txt}</title>
{APP_HEAD}
<style>
{SITE_CSS}
</style></head><body>
<div class="hd"><div class="top"><span class="title">每日报告 · {us_txt}{"（周末版）" if weekend else ""}</span>
{chk_html}{update_html(dt.datetime.now(dt.timezone.utc))}<!--NAV--><button id="reload" title="重新载入最新报告">↻ 刷新</button></div></div>
<div class="nav" id="nav"><div class="top">{final_light(state)}</div>
<div class="tabs" role="tablist">{btns}</div></div>
<div class="subwrap" id="subwrap">{subs}</div>
{panels}
<button id="totop" title="回到最上面">↑</button>
<script>
{SITE_JS}
</script></body></html>"""

    dated = os.path.join(REPORT_DIR, f"{today}.html")
    latest = os.path.join(REPORT_DIR, "最新报告.html")
    for p in (dated, latest):
        with open(p, "w", encoding="utf-8") as f:
            f.write(page)
    blocked = bool(crit) or (not weekend and not (mkt and scr))
    published = bool(PUBLISH) and not (STRICT and blocked)
    if published:
        publish(page, today)
    print(json.dumps({"report": dated, "latest": latest, "market_state": state, "weekend": weekend,
                      "ok": {k: bool(v) for k, v in res.items()}, "critical": [c["name"] for c in crit],
                      "warnings": [c["name"] for c in warn] + failed, "published": published}, ensure_ascii=False))
    if OPEN:
        webbrowser.open("file:///" + latest.replace("\\", "/"))
    if STRICT and blocked:
        sys.exit("数据核对没通过，网站保留上一份报告。")


if __name__ == "__main__":
    main()
