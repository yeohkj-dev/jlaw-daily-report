"""看门狗（watchdog）：5 个网站的 GitHub 工作流出错、到时间还没跑、或接力定时器停了，就发 Telegram 提醒。
用户 2026-12-08 要求：GitHub 没自动更新时要知道，而且错误信息要看得懂。

跑在 jlaw-daily-report 的「接力定时器」里（relay.py 每分钟调用 tick()，这里每 5 分钟真正检查一次），
所以不用外部服务、不用个人 token；只有这个仓库需要 TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID。
其他 3 个仓库是公开的，用内建的 GITHUB_TOKEN 读它们的运行记录；读不到错误 log 时只给链接。

提醒有 4 种（全部是规则写好的文字，没有 AI）：
  🚨 失败（工作流红色 ✗）：哪一步出错、错误最后几行、可能原因、怎么做，下面两个按钮（看完整错误 / 重新跑）
  ⚠️ 部分失败（工作流绿色，但「失败也继续」的某一步出错，例如 Telegram 没发出去）
  ⏰ 到时间还没跑（例：每日报告到马来西亚 10:00 还没有成功的运行）
  ⛔ 接力定时器停了（那个仓库之后都不会自动更新）
  ✅ 恢复：之前提醒过的工作流后来成功了
同一个工作流同一步同一天只提醒一次（盘中买点每 30 分钟跑一次，不会一直响）。

本机测试：python .github/watchdog.py --test [运行 id]   （把最近一次失败的运行做成提醒印出来；有 TELEGRAM_* 就真的发，标「测试」）
"""
import datetime as dt
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

MYT, ET = ZoneInfo("Asia/Kuala_Lumpur"), ZoneInfo("America/New_York")
MON_FRI, TUE_SAT, MON, EVERY = (0, 1, 2, 3, 4), (1, 2, 3, 4, 5), (0,), tuple(range(7))
TOKEN = os.environ.get("GITHUB_TOKEN", "")
TG_TOKEN, TG_CHAT = os.environ.get("TELEGRAM_BOT_TOKEN", ""), os.environ.get("TELEGRAM_CHAT_ID", "")
SEP = "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄"

# 仓库 → (网站名称, 网站链接, {工作流: (名称, 手动跑要多久, 手动跑的提示, 不用提醒的步骤)})
REPOS = {
    "yeohkj-dev/jlaw-daily-report": ("每日报告", "https://yeohkj-dev.github.io/jlaw-daily-report/", {
        "daily.yml": ("每日报告（网站 + 早报）", "30–60 分钟", "「谁启动的」留空。早报那天没发过才会发，不会重复。",
                      {"等 Yahoo 日线更新"}),
        "premarket.yml": ("盘前提醒", "1–2 分钟", "「谁启动的」留空。手动跑会强制再发一次，先确认 Telegram 真的没收到。", set()),
        "intraday.yml": ("盘中买点提醒", "1–2 分钟", "通常不用手动跑：30 分钟后下一次检查会自己再跑。连续好几次失败才需要处理。", set()),
    }),
    "yeohkj-dev/daily-stock-brief": ("观察清单简报", "https://yeohkj-dev.github.io/daily-stock-brief/", {
        "brief.yml": ("观察清单简报", "3–5 分钟", "「谁启动的」留空；「版本」留空会按美东时间自动判断。", set()),
    }),
    "yeohkj-dev/c9-dashboard": ("C9 美股看板", "https://yeohkj-dev.github.io/c9-dashboard/", {
        "update.yml": ("C9 看板更新", "3–5 分钟", "source 留空。", set()),
    }),
    "yeohkj-dev/public-mutual-dashboard": ("Public Mutual 基金看板", "https://yeohkj-dev.github.io/public-mutual-dashboard/", {
        "update-data.yml": ("基金数据更新", "2–5 分钟", "source 留空。基金价格马来西亚下午才公布。", set()),
    }),    "yeohkj-dev/luk-screener": ("Luk 选股", "https://yeohkj-dev.github.io/luk-screener/", {
        "screener.yml": ("Luk 选股（收盘版 + 模拟交易 / 盘前版）", "1–2 分钟",
                         "mode 选 close（收盘版 + 模拟交易）或 premarket（盘前版），source 留空。", set()),
    }),
}

# 到时间还没跑：(仓库, 工作流, 时区, 星期几, 排程时间, 最晚应该成功的时间)。在「最晚」之后 2 小时内检查一次。
DEADLINES = [
    ("yeohkj-dev/jlaw-daily-report", "daily.yml", MYT, TUE_SAT, "06:35", "10:00"),
    ("yeohkj-dev/jlaw-daily-report", "daily.yml", MYT, MON, "07:35", "10:30"),
    ("yeohkj-dev/jlaw-daily-report", "premarket.yml", ET, MON_FRI, "08:55", "09:35"),
    ("yeohkj-dev/daily-stock-brief", "brief.yml", ET, MON_FRI, "08:15", "09:15"),
    ("yeohkj-dev/daily-stock-brief", "brief.yml", ET, MON_FRI, "16:50", "17:50"),
    ("yeohkj-dev/c9-dashboard", "update.yml", ET, MON_FRI, "16:30", "17:15"),
    ("yeohkj-dev/public-mutual-dashboard", "update-data.yml", MYT, EVERY, "11:30", "21:00"),
    ("yeohkj-dev/luk-screener", "screener.yml", MYT, TUE_SAT, "09:00", "09:45"),     # 收盘版 + 模拟交易
    ("yeohkj-dev/luk-screener", "screener.yml", MYT, MON_FRI, "21:00", "21:40"),     # 盘前版
]

# 错误 log 里的关键字 → 可能原因 + 怎么做（由上往下，第一个符合的）
HINTS = [
    (r"数据核对没通过", "数据核对发现严重问题，为了不发布错的数据，网站保留上一份。",
     "隔 30 分钟再重新跑；连续两次都这样，把这条消息转给 Claude。"),
    (r"rate.?limit|429|Too Many Requests", "数据源限流（短时间内请求太多次）。", "等 30 分钟再重新跑。"),
    (r"rejected|non-fast-forward|failed to push|Updates were rejected|CONFLICT", "存档推送冲突（刚好有别的工作同时在存档）。",
     "直接重新跑一次就好。"),
    (r"HTTPError|URLError|timed? ?out|Timeout|ConnectionError|RemoteDisconnected|Max retries|Temporary failure|"
     r"Name or service not known|SSL|5\d\d Server Error|Bad Gateway|Service Unavailable",
     "数据源一时连不上或回应太慢（通常不是程序的问题）。", "隔 15–30 分钟再重新跑，通常就会成功。"),
    (r"Traceback|Error:|Exception", "程序出错（可能是数据源的格式改了）。",
     "先重新跑一次；同样的错误再出现，把这条消息转给 Claude 修。"),
]


def now_utc():
    return dt.datetime.now(dt.timezone.utc)


def gh(path, raw=False):
    """GitHub API GET。log 下载会转到另一个网址（302），那一段不能带 token，所以自己处理转址。"""
    url = path if path.startswith("http") else f"https://api.github.com{path}"
    hdr = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "watchdog"}
    if TOKEN:
        hdr["Authorization"] = f"Bearer {TOKEN}"

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    opener = urllib.request.build_opener(NoRedirect)
    try:
        with opener.open(urllib.request.Request(url, headers=hdr), timeout=30) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 307) and e.headers.get("Location"):
            with urllib.request.urlopen(urllib.request.Request(e.headers["Location"], headers={"User-Agent": "watchdog"}),
                                        timeout=60) as r:
                body = r.read()
        else:
            raise
    return body.decode("utf-8", "replace") if raw else json.loads(body or b"{}")


def myt(ts):
    t = dt.datetime.fromisoformat(ts.replace("Z", "+00:00")) if isinstance(ts, str) else ts
    return t.astimezone(MYT)


def e(x):
    return html.escape(str(x), quote=False)


# ---------- 错误 log：找出那一步最后几行 ----------
TS = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z ?")


def log_tail(log, step_no, steps, n=10):
    """job log 里每个执行过的步骤（Set up job 之后、Post 之前）各有一个「##[group]Run …」开头，按顺序对应 steps。
    回传 (那一步输出的最后 n 行, ##[error] 讯息)。对不上时用整份 log 最后一个 ##[error]。"""
    lines = [TS.sub("", l.rstrip("\r")) for l in log.split("\n")]
    run_steps = [s["number"] for s in steps if s.get("conclusion") not in ("skipped", None)
                 and s["name"] not in ("Set up job", "Complete job") and not s["name"].startswith("Post ")]
    heads = [i for i, l in enumerate(lines) if l.startswith("##[group]Run ")]
    seg = None
    if step_no in run_steps and len(heads) >= len(run_steps):
        k = run_steps.index(step_no)
        a = heads[k]
        b = heads[k + 1] if k + 1 < len(heads) else len(lines)
        seg = lines[a:b]
    if seg is None:
        errs = [i for i, l in enumerate(lines) if l.startswith("##[error]")]
        if not errs:
            return [], ""
        a = max([h for h in heads if h < errs[-1]] or [0])
        seg = lines[a:errs[-1] + 1]
    # 截到这一步的 ##[error] 为止：最后一个执行的步骤后面接着是 Post 清理的 log，不能算进来（2026-12-08 修）
    cut = next((i for i, l in enumerate(seg) if l.startswith("##[error]") or l.startswith("Post job cleanup.")), None)
    if cut is not None:
        seg = seg[:cut + 1] if seg[cut].startswith("##[error]") else seg[:cut]
    # 跳过「Run …」开头的命令和环境变量（到 ##[endgroup]）
    if "##[endgroup]" in seg:
        seg = seg[seg.index("##[endgroup]") + 1:]
    err = next((l[9:] for l in seg if l.startswith("##[error]")), "")
    out = [l for l in seg if l.strip() and not l.startswith("##[")]
    return [l[:160] for l in out[-n:]], err


def hint(text, conclusion):
    if conclusion == "timed_out" or "has timed out" in text or "exceeded the maximum execution time" in text:
        return "跑太久，超过时间上限被 GitHub 停掉（多半是数据源很慢）。", "隔 30 分钟再重新跑。"
    if conclusion == "startup_failure":
        return "GitHub 本身没能启动这个工作（GitHub 的问题，不是程序）。", "隔 15 分钟再重新跑。"
    for pat, why, todo in HINTS:
        if re.search(pat, text, re.I):
            return why, todo
    return "错误信息里没有常见的关键字。", "先重新跑一次；还是失败就把这条消息转给 Claude。"


# ---------- Telegram ----------
def send(text, buttons, test=False):
    if test:
        text = "🧪 <b>测试</b>（这是看门狗的示范提醒，不是真的出错）\n" + text
    if not (TG_TOKEN and TG_CHAT):
        print("[没有 TELEGRAM 设定，只印出来]\n" + text + "\n按钮：" + json.dumps(buttons, ensure_ascii=False), flush=True)
        return
    body = {"chat_id": TG_CHAT, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True,
            "reply_markup": {"inline_keyboard": [buttons]}}
    req = urllib.request.Request(f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        r.read()
    print("已发 Telegram：", text.split("\n")[0][:80], flush=True)


def wf_buttons(repo, wf, run_url=None):
    b = [{"text": "🔍 看完整错误", "url": run_url}] if run_url else []
    return b + [{"text": "▶️ 重新跑", "url": f"https://github.com/{repo}/actions/workflows/{wf}"}]


def wf_info(repo, wf):
    site, url, wfs = REPOS[repo]
    return site, url, wfs.get(wf, (wf, "几分钟", "", set()))


def failure_msg(repo, wf, run, job, step, soft):
    """🚨 / ⚠️ 提醒的文字。"""
    site, site_url, (label, mins, tip, _) = wf_info(repo, wf)
    tail, err = [], ""
    try:
        tail, err = log_tail(gh(f"/repos/{repo}/actions/jobs/{job['id']}/logs", raw=True),
                             step["number"] if step else -1, job.get("steps", []))
    except Exception as ex:
        print(f"  读不到 {repo} 的 log：{type(ex).__name__} {ex}", flush=True)
    text = " ".join(tail) + " " + err
    why, todo = hint(text, run["conclusion"])
    who = {"schedule": "GitHub 排程", "workflow_dispatch": "接力定时器/手动", "push": "推送"}.get(run["event"], run["event"])
    t0, t1 = myt(run["run_started_at"] or run["created_at"]), myt(run["updated_at"])
    head = (f"⚠️ <b>{e(label)}：有一步失败</b>（其余照常）" if soft else f"🚨 <b>{e(label)} 失败，没有更新</b>")
    L = [head,
         f"🏷 {e(site)} · {t0:%m-%d %H:%M}–{t1:%H:%M}（马来西亚时间）· {who}",
         f"❌ 出错的步骤：<b>{e(step['name'] if step else '（GitHub 没说是哪一步）')}</b>"]
    if not soft:
        L.append(f"🌐 <a href=\"{site_url}\">网站</a>保留上一份，没有坏掉。")
    L += ["", f"💡 <b>可能原因</b>：{e(why)}", f"👉 <b>怎么做</b>：{e(todo)}"]
    buttons = wf_buttons(repo, wf, run["html_url"])
    sname = (step or {}).get("name", "")
    if wf == "intraday.yml":                  # 盘中买点每 30 分钟自己再查，不用手动
        L[-1] = f"👉 <b>怎么做</b>：{e(tip)}"
    elif soft and "Telegram" in sname and wf == "daily.yml":
        L[-1] = "👉 <b>怎么做</b>：网站已经更新，只是 Telegram 没发出去。按下面「📨 补发早报」→ <b>Run workflow</b>，约 1 分钟收到。"
        buttons = [buttons[0], {"text": "📨 补发早报", "url": f"https://github.com/{repo}/actions/workflows/telegram-test.yml"}]
    elif not soft or "Telegram" in sname:
        L.append(f"↳ 按下面「▶️ 重新跑」→ <b>Run workflow</b> → 绿色 Run workflow。{e(tip)}约 {mins}。"
                 "不要按旧运行里的 Re-run。")
    if tail or (err and "exit code" not in err):
        L += ["", "<b>错误最后几行</b>（点开看）：",
              "<blockquote expandable>" + "\n".join(e(x) for x in (tail or [err])) + "</blockquote>"]
    elif not tail:
        L += ["", "（读不到错误内容，按「🔍 看完整错误」看）"]
    return "\n".join(L), buttons


# ---------- 检查 ----------
class Watch:
    def __init__(self, start=None):
        self.start = start or now_utc()
        self.seen = set()            # 看过的运行 id
        self.alerted = {}            # (仓库, 工作流, 步骤, 马来西亚日期) → True
        self.failing = {}            # (仓库, 工作流) → 失败的运行网址（等恢复）
        self.deadline_done = set()
        self.relay_miss = {}         # 仓库 → 连续几次没看到在跑的接力
        self.last = None

    def tick(self, now=None, force=False):
        now = now or now_utc()
        if not force and self.last and (now - self.last).total_seconds() < 290:
            return
        self.last = now
        for repo in REPOS:
            for part in (self.runs, self.deadlines, self.relay):
                try:
                    part(repo, now)
                except Exception as ex:      # 一时连不上：下一次再查，不影响接力
                    print(f"看门狗 {repo} {part.__name__}：{type(ex).__name__} {ex}", flush=True)

    def runs(self, repo, now):
        since = (now - dt.timedelta(hours=12)).strftime("%Y-%m-%dT%H:%M:%SZ")
        d = gh(f"/repos/{repo}/actions/runs?status=completed&per_page=40&created=>={since}")
        for run in sorted(d.get("workflow_runs", []), key=lambda r: r["updated_at"]):
            wf = run["path"].rsplit("/", 1)[-1]
            if run["id"] in self.seen or wf not in REPOS[repo][2]:
                continue
            if myt(run["updated_at"]) < self.start.astimezone(MYT) - dt.timedelta(minutes=10):
                self.seen.add(run["id"])     # 这一棒开始之前就结束的，上一棒已经处理
                continue
            self.seen.add(run["id"])
            self.check_run(repo, wf, run)

    def check_run(self, repo, wf, run, test=False):
        c = run["conclusion"]
        if c in ("cancelled", "skipped", "neutral"):
            return
        ignore = wf_info(repo, wf)[2][3]
        jobs = gh(f"/repos/{repo}/actions/runs/{run['id']}/jobs").get("jobs", [])
        bad = [(j, s) for j in jobs for s in j.get("steps", []) if s.get("conclusion") == "failure"
               and not s["name"].startswith("Post ") and s["name"] not in ignore]
        day = myt(run["updated_at"]).date()
        if c == "success" and not bad:
            if (repo, wf) in self.failing and not test:
                label = wf_info(repo, wf)[2][0]
                self.failing.pop((repo, wf))
                send(f"✅ <b>{e(label)} 已恢复</b>\n{myt(run['updated_at']):%m-%d %H:%M}（马来西亚时间）成功跑完，"
                     f"<a href=\"{REPOS[repo][1]}\">网站</a>已更新。", [{"text": "🌐 打开网站", "url": REPOS[repo][1]}])
            return
        soft = c == "success"
        j, s = bad[0] if bad else ((jobs or [{"id": 0, "steps": []}])[0], None)
        key = (repo, wf, s["name"] if s else c, day)
        if key in self.alerted and not test:
            print(f"{repo} {wf} 同一步今天已经提醒过，不再发", flush=True)
            return
        text, buttons = failure_msg(repo, wf, run, j, s, soft)
        send(text, buttons, test)
        if not test:
            self.alerted[key] = True
            if not soft:
                self.failing[(repo, wf)] = run["html_url"]

    def deadlines(self, repo, now):
        for r, wf, tz, days, start, due in DEADLINES:
            if r != repo:
                continue
            local = now.astimezone(tz)
            if local.weekday() not in days:
                continue
            mk = lambda hm: dt.datetime.combine(local.date(), dt.time(*map(int, hm.split(":"))), tz)
            t_start, t_due = mk(start), mk(due)
            key = (repo, wf, t_start)
            if key in self.deadline_done or not (t_due <= local <= t_due + dt.timedelta(hours=2)):
                continue
            since = (t_start - dt.timedelta(minutes=60)).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            runs = gh(f"/repos/{repo}/actions/workflows/{wf}/runs?per_page=20&created=>={since}").get("workflow_runs", [])
            if any(x["conclusion"] == "success" for x in runs):
                self.deadline_done.add(key)
                continue
            if any(x["status"] != "completed" for x in runs):
                continue                      # 还在跑：下一次再看
            self.deadline_done.add(key)
            if any(x["conclusion"] in ("failure", "timed_out", "startup_failure") for x in runs):
                continue                      # 已经发过「失败」提醒
            site, site_url, (label, mins, tip, _) = wf_info(repo, wf)
            send("\n".join([
                f"⏰ <b>{e(label)}：到时间还没有跑</b>",
                f"🏷 {e(site)} · 应该在 {t_start.astimezone(MYT):%m-%d %H:%M} 开始，到 {t_due.astimezone(MYT):%H:%M}"
                "（马来西亚时间）还没有成功的运行。",
                f"🌐 <a href=\"{site_url}\">网站</a>现在还是上一份。",
                "", "💡 <b>可能原因</b>：接力定时器或 GitHub 一时没有启动它。",
                f"👉 <b>怎么做</b>：按下面「▶️ 重新跑」→ <b>Run workflow</b> → 绿色 Run workflow。{e(tip)}约 {mins}。"]),
                wf_buttons(repo, wf))

    def relay(self, repo, now):
        if repo == os.environ.get("GITHUB_REPOSITORY"):
            return                            # 自己的接力当然在跑
        if self.relay_miss.get(repo, 0) == 0 and now.minute % 30 >= 5:
            return                            # 平常每半小时查一次；没看到在跑时每 5 分钟再查
        d = gh(f"/repos/{repo}/actions/workflows/relay.yml/runs?per_page=5")
        alive = any(x["status"] in ("in_progress", "queued", "waiting", "pending") for x in d.get("workflow_runs", []))
        if alive:
            if self.relay_miss.get(repo, 0) >= 3:
                send(f"✅ <b>{e(REPOS[repo][0])} 的接力定时器又在跑了</b>", [])
            self.relay_miss[repo] = 0
            return
        self.relay_miss[repo] = self.relay_miss.get(repo, 0) + 1
        if self.relay_miss[repo] == 3:        # 连续 3 次（约 15 分钟）都没在跑：交棒时会空几秒，不要误报
            send("\n".join([
                f"⛔ <b>{e(REPOS[repo][0])} 的接力定时器停了</b>",
                "这个仓库之后都不会准时自动更新（GitHub 自己的后备排程会晚好几个小时）。",
                "", "👉 <b>怎么做</b>：按下面「▶️ 重新起跑」→ <b>Run workflow</b> → 绿色 Run workflow。"
                "开始后会自己一直接力。", "↳ 如果页面写「This scheduled workflow is disabled」，先按 Enable workflow。"]),
                [{"text": "▶️ 重新起跑", "url": f"https://github.com/{repo}/actions/workflows/relay.yml"}])


WATCH = Watch()


def tick(now=None):
    WATCH.tick(now)


def test(run_id=None, repo="yeohkj-dev/jlaw-daily-report"):
    """把一次真实的失败运行做成提醒（标「测试」）。"""
    if run_id is None:
        runs = gh(f"/repos/{repo}/actions/runs?status=failure&per_page=20").get("workflow_runs", [])
        runs = [r for r in runs if r["path"].rsplit("/", 1)[-1] in REPOS[repo][2]]
        if not runs:
            print("没有失败的运行可以测试")
            return
        run = runs[0]
    else:
        run = gh(f"/repos/{repo}/actions/runs/{run_id}")
    w = Watch()
    w.check_run(repo, run["path"].rsplit("/", 1)[-1], run, test=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if "--test" in sys.argv:
        rest = [a for a in sys.argv[1:] if a != "--test"]
        test(int(rest[0]) if rest else None)
