"""Telegram 信息的统一排版（早报、周末版、盘前提醒、盘中买点提醒共用）。2026-12-07 用户要求「更好看、更好读」。

Telegram 的 HTML 模式只支持 b / i / u / s / a / code / pre / blockquote（含可展开的 <blockquote expandable>）。
规则：最上面一行写结论；段落之间用细分隔线；新闻标题截短；长名单只先显示前几个，其余收进「点开看」；
网站链接改成信息下面的按钮（telegram_send.py 读 JSON 的 buttons）。
morning_brief.web_html() 也用同一份文字做网站「早报」分页，它会把分隔线和 blockquote 去掉。
"""
import html

SEP = "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄"
SITE = "https://yeohkj-dev.github.io/jlaw-daily-report/"
RISK = "https://yeohkj-dev.github.io/risk-calculator/"


def e(x):
    return html.escape(str(x), quote=False)


def short(text, n=72):
    """新闻标题太长就截短（Telegram 手机上一行约 30 个中文字 / 60 个英文字母）。"""
    t = " ".join(str(text).split())
    return t if len(t) <= n else t[:n - 1].rstrip(" ,.;:-–") + "…"


def sign(x, d=1, unit="%"):
    """+1.2% / -0.8%，涨跌带小圆点。"""
    if x is None:
        return "—"
    dot = "🟢" if x > 0 else "🔴" if x < 0 else "⚪"
    return f"{dot} {x:+.{d}f}{unit}"


def news(link, title, n_src=1, n=72):
    """• 新闻标题（截短）· 12 家"""
    src = f" <i>· {n_src} 家</i>" if n_src and n_src >= 2 else ""
    return f'• <a href="{html.escape(link)}">{e(short(title, n))}</a>{src}'


def fold(lines, show=5, label="其余"):
    """前 show 行直接显示，其余收进可展开的引用框（Telegram 上点一下展开）。回传行的 list。"""
    lines = [x for x in lines if x]
    if len(lines) <= show + 1:
        return lines
    rest = lines[show:]
    return lines[:show] + [f"<blockquote expandable><i>{label} {len(rest)} 项（点开）</i>\n" + "\n".join(rest) + "</blockquote>"]


def box(lines):
    """整段收进可展开的引用框（例如 Luk 名单）。"""
    lines = [x for x in lines if x]
    return ["<blockquote expandable>" + "\n".join(lines) + "</blockquote>"] if lines else []


def section(title, lines):
    """一段：分隔线 + 粗体标题 + 内容。段落之间留空行（telegram_send.split 在空行切）。"""
    return ["", SEP, f"<b>{title}</b>", *lines]


def buttons(light_key=None):
    """信息下面的按钮：每日报告、仓位计算（按今天的灯号预选）。"""
    risk = RISK + (f"?light={light_key}" if light_key else "")
    return [[{"text": "📊 每日报告", "url": SITE}, {"text": "🧮 仓位计算", "url": risk}]]


FOOT = "<i>规则整理，不是 AI 判断 · 仅供学习，不构成投资建议</i>"
