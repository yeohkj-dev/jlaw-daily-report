# -*- coding: utf-8 -*-
"""「回测」分页（2026-12 改版加入）：一页看完每个系统测过什么、结果怎样、结论是什么。

只放策略结果，不放用户的持仓或账户。数字不在这里另外抄一份：
  * A0 / 放量突破 / 即将突破：读 jlaw_daily_screen.py 的 BEST_BT / MTF_BT / PRE_BT（和每日选股页面同一组常数）
  * 主题雷达：读 theme_radar.py 的 BT
  * 量化：读 量化/data/signals.json（每天重算）
  * 模拟交易：读 模拟交易/state.json（每天重算）
  * 选股回测（META / VCP / Stage / Luk）、K线形态：结论来自 回测/conclusions.json 和 回测/K线形态/README.md，是固定文字；重跑回测后要人工同步 FIXED
每个 % 都写「跟什么比」和「每投入 $1 万约多少」。完整报告是 docs/ 里的静态文件（bt_screen.html / bt_prebrk.html / bt_mtf.html，重跑后要再复制一次）。
"""
import html
import json
import os

# 固定结论（来源和最后一次跑的日期写在每一行；重跑后人工同步）
FIXED = dict(
    vcp=dict(n_old=977, r_old=0.10, n=1130, r=0.07, wait_n=654, wait_r=0.01, brk_n=476, brk_r=0.16, run="2026-12-24"),   # 回测/backtest.py，VCP 突破点修正后重跑
    meta=dict(r=0.09, win=24, run="2026-11-05"),          # 回测/conclusions.json
    luk=dict(ex=0.5, run="2026-11-05"),
    stage=dict(lo=-0.8, hi=-0.3, run="2026-11-05"),
    kline=dict(n=43, run="2026-11-07"),
)
CHECKS = [      # 规则核对记录（每做一次加一行，最新的在上面）
    ("2026-12-24", "8 个检查员逐页、逐条规则对代码和来源。找到 14 个问题并已修正：日线缺一天没有提醒（最重要）、综合名单把还没突破的 VCP 当买点、"
                   "量化用了除息调整价、VCP 突破点会跟着收盘变、A0 多算了回测没有的一项等。VCP 回测已用修正后的规则重跑。"),
]


def _load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def build(out_dir):
    """回传 (小字, html)。任何一个来源读不到，那一行就写「读不到」，不影响其他行。"""
    import jlaw_daily_screen as js
    try:
        import theme_radar
        TB = theme_radar.BT
    except Exception:                                      # 主题雷达模块载入失败不影响这一页
        TB = None
    b, m, q = js.BEST_BT, js.MTF_BT, js.PRE_BT
    F = FIXED
    usd = lambda pct: f"约 {'+' if pct >= 0 else '−'}${abs(pct) * 100:,.0f}"
    rows = []

    def row(name, tested, result, per10k, verdict, cls, run):
        rows.append(f'<tr><td><b>{name}</b></td><td data-l="测了多久">{tested}<div class="s">最后一次跑：{run}</div></td><td data-l="结果">{result}</td>'
                    f'<td class="n" data-l="每 $1 万">{per10k}</td><td><span class="v {cls}">{verdict}</span></td></tr>')

    row("A0 回测最佳<div class=\"s\">META 就绪 + RS ≥ 90，拿 60 个交易日</div>", f"20 年（2006–2026）· {b['n']:,} 笔",
        f"每笔平均比<b>同期买 SPY</b> 多 <b>{b['ex']:+.2f}%</b>，胜率 {b['win']}%。SPY 在 200 天线上的信号 {b['up_ex']:+.2f}%，线下 {b['dn_ex']:+.2f}%（等于白做）。"
        f"<br>放进账户（SPY 在 200 天线上才买、闲钱放 QQQ）：每年 <b>+19.3%</b>，一直拿 QQQ 是 +14.4%。最大回落约 −54%，和 QQQ 一样。",
        f"{usd(b['ex'])}／笔", "目前找到最好的", "g", "2026-11-08")
    row("放量突破 50 日高<div class=\"s\">等 2 小时买点，拿 60 个交易日</div>", f"21 年日线 · 3 年 2 小时线（{m['brk_n']:,} 笔）",
        f"比<b>同期买 SPY</b>：21 年次日开盘买每笔 <b>{m['brk_21y']:+.2f}%</b>；近 3 年次日开盘买 {m['brk_d0']:+.2f}%，等 2 小时买点 <b>{m['brk_2h']:+.2f}%</b>。",
        f"{usd(m['brk_21y'])}／笔（21 年）", "有用，但优势薄", "y", "2026-11-10")
    row("即将突破 · 等放量<div class=\"s\">盘中穿过突破价 + 量 ≥ 平常 2 倍</div>", f"3 年 60 分钟线 · {q['r1_n']:,} 笔",
        f"每笔比<b>同期买 SPY</b> 多 <b>{q['r1']:+.2f}%</b>，但统计上还不算可靠（t = {q['r1_t']}，要 2 以上）。约 {q['fail_pct']}% 的提醒当天收盘跌回突破价下面。",
        f"{usd(q['r1'])}／笔", "还没证实", "y", "2026-11-13")
    v = F["vcp"]
    row("J Law META 回调 / VCP 突破<div class=\"s\">原版卖法：5R 目标</div>", "3.8 年（2023-01 至 2026-11）· 约 2,250 只",
        f"单位是 R（1R = 买价到止损的距离，+0.10R = 每冒 $100 风险平均赚 $10）。META 每笔 <b>+{F['meta']['r']:.2f}R</b>，胜率 {F['meta']['win']}%。"
        f"<br>VCP（突破点修正后重跑）：全部 {v['n']:,} 笔 <b>+{v['r']:.2f}R</b>；其中还没突破就买的 {v['wait_n']} 笔 +{v['wait_r']:.2f}R，"
        f"已经突破的 {v['brk_n']} 笔 <b>+{v['brk_r']:.2f}R</b>。所以综合名单等突破才算买点。",
        f"每冒 $100 风险：META +${F['meta']['r'] * 100:.0f}，VCP 突破后 +${v['brk_r'] * 100:.0f}", "优势很薄", "y", f"META {F['meta']['run']} · VCP {v['run']}")
    row("Luk 三个名单", "3.8 年 · 上榜后 20 天", f"平均比<b>同期 SPY</b> 多约 <b>+{F['luk']['ex']}%</b>，但全靠少数大赢家：中位数是落后 SPY 0.9–1.7%。",
        f"{usd(F['luk']['ex'])}／只（20 天）", "优势薄，靠少数大赢家", "y", F["luk"]["run"])
    if TB:
        row("主题雷达<div class=\"s\">行业组 RS 排进前 10%</div>", "约 20 年 · 每月",
            f"之后 12 个月比<b>全部股票等权平均</b>（不是 SPY）多 <b>{TB['top12'] * 100:+.1f}%</b>，24 个月 {TB['top24'] * 100:+.1f}%。"
            f"每年约 {TB['per_year']} 次，只有 {TB['big'] * 100:.0f}% 变成大主题（随便挑也有 {TB['base_big'] * 100:.0f}%）。★ 股票的条件没有单独回测过。",
            f"{usd(TB['top12'] * 100)}（12 个月）", "小优势，不能提前看到主题", "y", "2026-11-13")
    row("Stage 1→2 候选 / Stage 2 名单", "3.8 年 · 上榜后 20 天", f"平均<b>落后同期 SPY</b> {abs(F['stage']['hi'])}–{abs(F['stage']['lo'])}%。只当强势股清单，不是买点。",
        "—", "没有优势", "r", F["stage"]["run"])
    row(f"K线形态（{F['kline']['n']} 种）", "20 年（2005 起）", "没有一种通过「有效」的标准（比同一天全部股票平均：20 天多 ≥0.25%、60 天多 ≥0.4%、统计上够可靠（t ≥ 2）、而且 ≥70% 的年份方向对）。"
        "所以综合名单 2026-12-24 起不用K线形态。", "—", "没有优势", "r", F["kline"]["run"])
    S = _load(os.path.join(out_dir, "量化", "data", "signals.json"))
    try:
        G = S["grid"]
        best = max((x["avgR"], k) for k, x in G.items() if x and k.endswith("动量名单") and x["n"] > 300)[1]
        g = G[best]
        row("量化：动量名单 + 买点规则<div class=\"s\">最好的一格（每天重算）</div>", f"约 3–4 年 · {g['n']:,} 笔",
            f"每笔 <b>{g['avgR']:+.2f}R</b>（每冒 $100 风险平均赚 ${g['avgR'] * 100:.0f}），胜率 {g['win'] * 100:.0f}%；赚的时候平均 {g['avg_win'] * 100:+.0f}%、"
            f"亏的时候 {g['avg_loss'] * 100:+.0f}%（股价本身涨跌，不是跟谁比）。历史短、有幸存者偏差。",
            f"每冒 $100 风险 +${g['avgR'] * 100:.0f}", "历史太短", "y", html.escape(str((S.get("now") or {}).get("date", "每天"))))
    except Exception:
        row("量化：动量名单 + 买点规则", "—", "这次读不到量化的回测结果，请看下面的完整量化报告。", "—", "读不到", "y", "—")
    P = _load(os.path.join(out_dir, "模拟交易", "state.json"))
    try:
        qq = P["bench_ret"]["QQQM"] * 100
        n_tr = len([o for o in P.get("orders") or [] if o.get("sym") not in ("QQQM",)])
        row("模拟交易（真实行情，不是回测）<div class=\"s\">A0 名单 + 闲钱放 QQQM</div>", f"2026-12-07 起 · 第 {P['days']} 个交易日",
            f"账户 <b>{P['ret'] * 100:+.1f}%</b>，一直拿 QQQM 是 {qq:+.1f}%，一直拿 SPY 是 {P['bench_ret']['SPY'] * 100:+.1f}%。"
            + ("到现在还没买过个股（SPY 在 200 天线下面，或名单没有股票），所以和 QQQM 一样。" if n_tr == 0 else f"个股买卖 {n_tr} 笔。"),
            f"$2,000 → ${P['equity']:,.2f}", "进行中", "b", html.escape(str(P.get("asof", ""))))
    except Exception:
        row("模拟交易（真实行情）", "—", "这次读不到模拟账户，请看「模拟交易」分页。", "—", "读不到", "b", "—")

    recs = "".join(f"<li><b>{d}</b>：{html.escape(t)}</li>" for d, t in CHECKS)
    body = f"""<style>
.bt{{max-width:1080px;margin:0 auto;padding:4px 16px 24px;font-size:14px;line-height:1.65;color:#222}}
.bt .card{{background:#fff;border:1px solid #e3e6eb;border-radius:12px;padding:14px 16px;margin:12px 0}}
.bt h3{{margin:0 0 6px;font-size:17px}}.bt .s{{color:#667085;font-size:12px;font-weight:400}}
.bt table{{border-collapse:collapse;width:100%;font-size:13.5px}}.bt th,.bt td{{padding:9px 8px;border-bottom:1px solid #eee;text-align:left;vertical-align:top}}
.bt td:first-child{{min-width:150px}}.bt td:nth-child(3){{min-width:300px}}.bt .n{{white-space:nowrap}}
.bt .v{{display:inline-block;font-size:12px;padding:2px 9px;border-radius:99px;white-space:nowrap;font-weight:600}}
.bt .g{{background:#e6f4e8;color:#006c10}}.bt .y{{background:#fff4dc;color:#9a5b00}}.bt .r{{background:#fdecea;color:#b3262a}}.bt .b{{background:#e8f0fb;color:#1e3a5f}}
@media (max-width:700px){{.bt table,.bt tbody,.bt tr,.bt td{{display:block;width:auto;min-width:0!important}}.bt tr:first-child{{display:none}}
.bt tr{{border-bottom:1px solid #e3e6eb;padding:10px 0}}.bt td{{border:0;padding:3px 0;white-space:normal!important}}.bt td[data-l]::before{{content:attr(data-l) "：";color:#667085;font-size:12px}}
.bt td:first-child b{{font-size:15px}}.bt{{padding-left:10px;padding-right:10px}}}}
.bt .lk a{{display:block;padding:9px 0;border-bottom:1px solid #f0f1f4;color:#1565C0;text-decoration:none;font-weight:600}}.bt .lk a span{{display:block;color:#667085;font-size:12px;font-weight:400}}
</style>
<div class="bt">
<div class="card"><h3>每个系统测过什么、结果怎样</h3>
<div class="s" style="margin-bottom:6px">一行一个系统。每个 % 都写了是跟什么比；「每 $1 万」= 每投入 $1 万、平均一笔大约多赚多少。回测只有今天还在交易的股票（幸存者偏差），真实结果会差一些；还没扣手续费。</div>
<div class="tw"><table><tr><th>系统</th><th>测了多久</th><th>结果，跟什么比</th><th>每 $1 万</th><th>结论</th></tr>{"".join(rows)}</table></div></div>
<div class="card lk"><h3>完整报告</h3>
<a href="quant.html" target="_blank">量化完整报告 ↗<span>8 个信号的市场状态分、23 年择时回测、个股进出场规则（每天更新）</span></a>
<a href="bt_screen.html" target="_blank">选股回测报告 ↗<span>J Law META / VCP、Stage、Luk 名单，2023-01 至 2026-11（VCP 是修正前的版本，修正后的数字看上面的表）</span></a>
<a href="bt_mtf.html" target="_blank">多时间框架研究报告 ↗<span>日线、周线、1 / 2 / 4 小时的买点和卖点，哪个时间框架有用</span></a>
<a href="bt_prebrk.html" target="_blank">即将突破回测 ↗<span>盘中穿过突破价 + 放量，20 年日线和 3 年 60 分钟线</span></a>
<a href="theme_research.html" target="_blank">主题雷达研究 ↗<span>价格指标能不能提前看到大主题</span></a>
<a href="https://github.com/yeohkj-dev/jlaw-daily-report/blob/main/%E5%9B%9E%E6%B5%8B/K%E7%BA%BF%E5%BD%A2%E6%80%81/README.md" target="_blank" rel="noopener">K线形态回测结果表 ↗<span>43 种形态的 20 年结果（在 GitHub 上）</span></a>
</div>
<div class="card"><h3>规则核对记录</h3><div class="s">每次把网站的筛选条件和规则对一次代码和来源，就记一行。</div>
<ul style="margin:6px 0 0;padding-left:20px">{recs}</ul></div>
<div class="s" style="padding:0 4px">规则计算，不是 AI 生成。过去的结果不代表将来。仅供学习，不构成投资建议。</div>
</div>"""
    return f"{len(rows)} 个系统 · 6 份报告", body
