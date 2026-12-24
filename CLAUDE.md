# 交接说明（给以后接手的 Claude / 任何人）

> 用户以后只会说「去看 https://github.com/yeohkj-dev/jlaw-daily-report 」。先读完这一页再动手。
> 这个系统**完全在 GitHub 上自动运行**，不依赖任何 Claude 账号，也不需要用户的电脑开着。

## 1. 这是什么

| 项目 | 网址 |
|---|---|
| 每日报告网站 | https://yeohkj-dev.github.io/jlaw-daily-report/ |
| 本仓库（公开） | https://github.com/yeohkj-dev/jlaw-daily-report |
| 仓位风险计算器（另一个仓库，被报告的「风险计算」分页嵌入） | https://yeohkj-dev.github.io/risk-calculator/ · https://github.com/yeohkj-dev/risk-calculator |
| 自动运行记录 | https://github.com/yeohkj-dev/jlaw-daily-report/actions |

用户是马来西亚的美股交易者（GMT+8），用这些资料规划投资。用户用**简体中文**沟通，报告也全部是简体中文。

### 网站分页
2026-11-06 起分页分成 **4 大类**（`tools/jlaw_daily_report.py` 的 `GROUPS`），每类下面是小分页；网站默认打开「今天怎么做 → 综合名单」：
- **今天怎么做**：综合名单 · 早报 · 风险计算
- **大盘**：大盘报告 · 量化系统 · 每周展望
- **选股**：每日选股 · 主题雷达 · Luk 选股
- **新闻·业绩**：今日新闻 · 业绩与估值

面板仍是平的 `<div class="panel" id="p-<key>">`（`published_panel()` 靠这个取上一份）；小分页按钮的 class 是 `stab`（不要用 `sub`，各分页内容里 `.sub` 是小字样式）。记住上次打开的小分页用 localStorage `jlaw-tab2`。用户要求网站简单、不要太多分页，加新内容优先放进现有分页或大类。

| 分页 | 程序 | 内容 |
|---|---|---|
| 早报 | `tools/morning_brief.py` | 昨晚美股发生什么、相关新闻（为什么）、行业、大公司异动、今晚要看什么 |
| 大盘报告 | `tools/market_regime.py` + `tools/positioning.py` | J Law 大盘体温计（躺赚 / 警戒 / 血汗钱）、恐惧指数（CNN + VIX）、行业 ETF 追踪、信用市场（科技 / AI 公司债利差）、见底信号；最后是「大资金在哪里买卖」（只在平日跑，周末沿用上一份） |
| 每日选股 | `tools/jlaw_daily_screen.py` | A0 回测最佳、A3 放量突破、A4 即将突破（等放量）、J Law META 回调、VCP 突破、观察名单、Stage 1→2 候选、Stage 2 名单 |
| Luk 选股 | `tools/luk_screens.py` | Martin Luk 的 Leaders / Strong Day / Gappers（条件来自 Luk 本人公布的 TradingView 设置） |
| 主题雷达 | `tools/theme_radar.py`（2026-11-13 加入，见 §6d） | 85 个主题 / 行业 ETF 的状态（进行中 / 刚转强 / 接近中 / 转弱中）、每个 ETF 前十大持股和行业组里「RS ≥ 90 且 Stage 2」的 ★ 股票；只在平日跑，周末沿用上一份 |
| 今日新闻 | `tools/news_digest.py` + `tools/weekly_events.py` | 上面是本周重大事件（周末是本周回顾 + 下周看点），下面是当天新闻 |
| 业绩与估值 | `tools/earnings_options.py` + `tools/earnings_valuation.py` | 最上面「财报前的期权」；下面是 11 个板块各前 10 大公司的业绩、指引原文（SEC 8-K）、两年估值情景 |
| 每周展望 | `tools/weekly_outlook.py` | 9 个因素打分判断下周方向（周日更新） |
| 综合名单 | `量化/combined.py`（由 `combined_tab()` 在每日选股、Luk 选股之后运行，写 `量化/data/combined.html`） | 量化红绿灯和 J Law 大盘灯取较严的；J Law 就绪/观察、量化动量前 40、Luk 名单合并。分三组：买点已出现（META 回调就绪、VCP 当天带量站上突破点、量化买点）/ 等买点（VCP 就绪还没突破，或 ≥2 个系统看好）/ 要小心（J Law 或量化名单里收盘跌破 50 日线，显示 RS 最高的 15 只）。**2026-12-24 起不用K线形态**（见 §8） |
| 量化系统 | `量化/run.py`（分页内容 `量化/data/tab.html`，完整报告发布成 `docs/quant.html`） | 8 信号市场状态分、个股交易开关（进攻 / 谨慎 / 现金）、今天出现买点的动量股、链接到完整量化报告（研究、23 年回测、进出场规则） |
| 风险计算 | `tools/jlaw_daily_report.py` 里的 `risk_tab()` | 用 iframe 嵌入风险计算器，网址带 `?light=green|yellow|red`（按大盘状态预选灯号） |

### RS Rating（2026-11-07 加入）
- `tools/rs_rating.py`：IBD 式 1–99。分数 = `2×c/c[63] + c/c[126] + c/c[189] + c/c[252]`，在量化系统的股票池（`量化/data/stocks/`，约 2,250 只）里排百分位。`jlaw_daily_report.py` 的 `main()` 一开始就算（每日选股、Luk、综合名单要读），写 `量化/data/rs_rating.json`，发布时把 1–99 门槛表写成 `docs/rs_table.json`。
- 显示：每日选股、Luk 选股、综合名单的股票代码旁有「RS 92」小标记（`badge()`）；每日选股最后有「D. RS Rating 前 30」（`top_table()`）。
- **每日选股「A0. 回测最佳」（2026-11-08 加入）**：META 就绪（A1 同条件）里 RS ≥ 90 的股票，附白话做法（次日开盘买、收盘比买价跌 8% 次日开盘卖、预挂 −12% 保护单、否则拿 60 个交易日、每只约账户 12.5%）、按今天收盘估的 −8% / −12% 价位、最迟卖出日（只跳周末，标「约」），以及今天 SPY 在不在 200 天线上（回测里 SPY 在 200 天线下时这系统没优势 → 页面写「不开新仓」；账户回测 SPY 跌破就不买、没持股的钱放 QQQ 每年 +19.3% vs 一直拿 QQQ +14.4%，见用户本机 交易系统总结 8d）。回测数字是 `jlaw_daily_screen.py` 顶部的 `BEST_BT` 常数（来自 `回测/meta_trades20_rs.pkl`、`回测/K线形态/rs_sys20.json`），重跑回测要人工同步。RS 门槛不要放宽：RS ≥ 80 在 2016–2026 账户回测 10 次全输 SPY。
- 排名日 = 最近一个 ≥90% 股票有收盘的交易日（Yahoo 收盘后一段时间只有部分股票更新）。如果不是最新交易日（个股和 SPY 取较新的），三个名单上方显示红字提示、RS 标记带「*」（`stale_note()`），用户要求「RS 是前天的要让我知道」。
- 数据核对：前 40 名收盘价逐只对 TradingView 选股器 `close`（差 ≤0.5%）；3 个月涨幅对 `Perf.3M` 看差距中位数 ≤5 个百分点（日历月 vs 63 根K线，只用来抓拆股之类的大错）。排名日不是最新交易日时这项跳过并提醒。
- 2026-11-07 用户决定 TradingView 的 Pine 指标**不放 RS Rating**（TradingView 读不到每天的门槛表），RS Rating 只在这个网站。`docs/rs_table.json` 仍照常发布，目前没有程序读它。

`tools/jlaw_daily_report.py` 依次运行各模块，合并成一个多分页网页，写到 `docs/`（GitHub Pages 从 `main` 分支的 `docs/` 发布）。页头有更新时间、下次更新时间和「数据核对」汇总。

### 被收购股票排除、RS 排序、大资金、财报期权（2026-11-11 加入）
- **被收购股票**：`jlaw_daily_screen.find_deals()` 每天写 `每日选股/deals.json`。规则：近 60 个交易日有一天涨 ≥15%，之后最近 10 天最高最低差 ≤3%、平均每天振幅 ≤1%（股价被钉在收购价）；或近 30 天新闻标题说被收购、股价几乎不动。每日选股所有名单、RS 前 30、Luk（另外排除「月涨 >15% 但周波动 <0.6%」）、综合名单都排除这些股票，每日选股页面列出排除了哪些。第一次运行抓到 BRZE（Salesforce $47.50）、OPCH、PTC（Schneider Electric $205，2026-10-05 宣布），都已人工确认是真的收购。
- **RS 沿用旧排名**：`rs_rating.load()` 会读上一次存的 `rs_rating.json`（最多 7 天前），并用 Yahoo SPY 找真正最新的已收盘交易日（`market_session()`）；排名不是最新时名单上方红字提示、RS 标记带「*」。今天算不出来（例如股票数据下载失败）也会这样沿用（用户 2026-11-11 要求）。
- **按 RS 排序**：每日选股、Luk、综合名单的名单都按 RS Rating 由高到低排（Luk 先按原条件取前 N 只，再按 RS 排）。
- **大资金（`tools/positioning.py`）**：① CFTC Traders in Financial Futures（Socrata 数据集 `gpe5-46if`，免费、不用登录）的标普 / 纳指 / 罗素迷你期货：杠杆基金（对冲基金、CTA）和资产管理人的净持仓、按期货价换成美元、比上周、3 年百分位；② CTA 趋势模型（**估算**，不是真实数据）：标普 20/60/120/250 天趋势信号平均 × min(1, 15% ÷ 20 天波动)，假设最大仓位 $150B（`CTA_MAX`），算出明天每个信号的翻转价、跌破 / 站上会卖 / 买多少。页面已写明这是模型、金额只是数量级。输出 `大盘报告/资金持仓_<日期>.json`（不进仓库）。页面在 CFTC 表上方写「这一份是哪天的持仓、哪天公布、下一份预计哪天公布」（周二持仓、周五美东 15:30 公布，假日可能延到下周一），CTA 估计上方写「按哪天收盘算、对哪天有效」（用户 2026-11-13 要求）。**核对**（都进页头「数据核对」）：CFTC 数据库 vs CFTC 官网文字版周报 `financial_lf.htm`（净持仓、比上周要完全一样）；Yahoo 期货价 vs TradingView `CME_MINI:ES1!` 等（global 选股器，差 ≤0.3%）；CTA 用的 Yahoo `^GSPC` 收盘 vs CBOE 官方日线 `cdn.cboe.com/.../_SPX.json`（260 天逐日 ≤0.05%，4 个翻转价重算）。2026-11-11 人工核对全部一致。
- **财报期权（`tools/earnings_options.py`）**：业绩估值 JSON 里 14 天内要公布业绩的公司 + `pending.json` 的股票，取财报后第一个到期日的 Yahoo 期权链（要 crumb，`common.yahoo_crumb`）：平值跨式 ÷ 现价 = 预期波动（有买卖价用中间价，没有用最后成交价），用隐含波动率再算一次核对（只在 IV > 5% 时，收盘后 Yahoo 的 IV 常是 0）；最后成交超过 3 天会提醒；上方看涨未平仓最多、下方看跌未平仓最多、最大痛点、看跌 / 看涨未平仓比；财报日对业绩估值的日期。两个模块的核对都进页头「数据核对」。

### 页面简化和外观（2026-11-12）
- **只有一个最终灯号**：页头 `final_light()` 显示「今天最终灯号」（综合名单算的：量化红绿灯和 J Law 大盘灯取较严的，`combined_tab()` 填 `FINAL`）；综合名单没算出来时退回显示 J Law 大盘状态。量化分页的灯改叫「量化绿灯 / 黄灯 / 红灯」（`量化/simple.py`），和最终灯号不同时 `with_final()` 在分页最上面加提醒（`<!--FL-->` 记号，沿用上一份时会先删旧的）。每日选股 A0 在 J Law 红灯时写「只观察，先不买」。不要再让任何分页自己写「今天怎么做」的结论。
- **每天一样的文字收起来**（`<details class="fold">`）：A0 / A3 的规则和回测、大盘报告的 K线回测提示、观察名单、RS 前 30、图表、业绩逐家明细、11 个板块、新闻按主题。Stage 名单先显示 20 只（`STAGE_SHOW`），Luk 每个名单先显示 15 只（`LUK_SHOW`）。新加的固定说明也照这样收起来，让当天数据排前面。
- **大盘报告顺序**：灯号 → 信号 → 见底信号 → 大资金在哪里买卖（`<!--POS-->` 记号，`pos_part()` 填）→ 行业 → 恐惧指数 → 信用。
- 小分页那一排（`.subwrap`）固定在页头下面（JS 量页头高度设 `top`）；「↑ 顶部」按钮在每个分页往下拉 200px 后出现（2026-11-18 用户要求）。
- **每段都写数据日期（2026-11-24 用户要求）**：`stamp()` 在每个分页最上面和每个 h3 标题下面加「📅 数据：… · 取得：…（GMT+8）」（`.asof`）。「数据」= 那一段用的是哪天的数据（美股收盘日、CFTC 持仓日、新闻时间窗、债券报价日…），「取得」= 网站抓数据的时间（`DONE_AT`，每个模块跑完的时间；量化用 summary.json 的修改时间）。每个分页的标签和例外段落在 `main()` 的 `labels`；模块的 JSON 可以带 `asof`（`{标题开头: 标签}` 或字符串）。新增段落或新模块时，要确认标签正确（尤其数据日期和其他段不同的）。沿用上一份的分页原本就有标签，不重盖。
- **外观**都在 `jlaw_daily_report.py` 的页面 CSS / JS：渐变页头、卡片阴影、表格悬停、`.fold` 样式；每个分页最上面的「本页目录」小按钮由 JS 按 h3 自动生成（≥4 个 h3 才有，`<details>` 里的不算）；右下角「↑ 顶部」按钮。各模块仍是内联样式，页面 CSS 只加不冲突的规则。
- CBOE 核对只比两边都有的日子（GitHub 运行时 CBOE 常常还没有当天）。
- **手机 App 图标「Daily Update」（2026-12-10 用户要求）**：网站可以「加到主画面」（iPhone Safari 分享 → 加入主画面；Android Chrome → 安装应用），全屏打开。固定文件在 `docs/`：`manifest.webmanifest`（name / short_name = Daily Update）、`icon-192.png`、`icon-512.png`、`icon-maskable-512.png`、`apple-touch-icon.png`（深蓝渐变 + 三根K线 + 「J Law」）。`jlaw_daily_report.py` 的 `APP_HEAD` 加在页面 `<head>`（绝对路径 `/jlaw-daily-report/`，历史页也能用）。App 模式（`display-mode: standalone`）页头出现「↻ 刷新」按钮；离开超过 30 分钟再打开自动重新载入。**故意不用 service worker**（不缓存，避免看到旧报告）。

## 2. 自动运行（GitHub Actions）

| 工作流 | 时间（UTC） | 马来西亚时间 | 做什么 |
|---|---|---|---|
| `.github/workflows/daily.yml`「每日报告」 | 周一至五 22:30；周日 23:30 | 周二至六 06:30；周一 07:30 | 生成报告 → 发布网站 → 发 Telegram 早报（周一发周末版） → 把数据提交回仓库 |
| `.github/workflows/premarket.yml`「盘前提醒」 | 周一至五 12:00–14:40 每 20 分钟 | 美国冬令时约晚上 10:00，夏令时约 9:00 | 只在美东 08:50–09:29 之间（开市前约 30 分钟）发 Telegram 盘前提醒，一天只发一次 |
| `.github/workflows/intraday.yml`「盘中买点提醒」 | 周一至五 13:05–21:35 每 30 分钟 | 晚上 9:30 至早上 5:30 | 读 `每日选股/pending.json`，2 小时K线出现买点就发 Telegram（同一只同一天一次，记录在 `早报/_intraday_sent.json`） |
| `.github/workflows/telegram-test.yml`「Telegram 测试」 | 只能手动 | — | 把最新早报再发一次，测试 Telegram 设置 |
| `.github/workflows/watchdog-test.yml`「出错提醒测试」 | 只能手动 | — | 把最近一次真的失败做成出错提醒发 Telegram（标「🧪 测试」） |

- **Secrets**（仓库 Settings → Secrets and variables → Actions）：`TELEGRAM_BOT_TOKEN`、`TELEGRAM_CHAT_ID`。由用户自己填，**不要让用户把 token 贴给你，也不要代填**。
- 平日版用 `--strict`：数据核对有严重问题时这次运行失败、网站保留上一份，GitHub 会发邮件给用户。
- 周末版不重跑大盘、选股、Luk、早报，改用网站上一份（`published_panel()` 从 `docs/index.html` 取出分页）。
- **GitHub 会停用 60 天没有活动的公开仓库排程**。机器人每天都会提交，所以正常不会发生；如果 Actions 页面出现「This scheduled workflow is disabled」，点 **Enable workflow** 即可。
- 手动运行：Actions → 选工作流 → **Run workflow**。
- **没有自动更新时（手动补跑，给用户的步骤）**：完整图文版在用户电脑 `D:\AI\Claude AI\GitHub手动更新步骤.html`（4 个网站都有）。重点：
  1. 每日报告：Actions → 每日报告 → Run workflow →「谁启动的」**留空**（写 timer 会被当成排程，10 小时内更新过就跳过）→ 绿色 Run workflow。约 30–60 分钟（先等 Yahoo 日线，最长约 2 小时）；变绿后 1–2 分钟网站更新。早报同一天只发一次。只在美股收盘后到下次开市前跑（马来西亚约 06:00–22:00），盘中跑会用到未收盘数据。
  2. 红色 ✗：网站保留上一份；隔 30 分钟再按 Run workflow，**不要按旧运行的 Re-run**（用旧版程序）。
  3. 盘前提醒：同样 Run workflow、留空；手动会**强制再发**一次。盘中买点提醒不用手动跑。
  4. 「接力定时器」应一直有一个在跑，没有就按它的 Run workflow。
  5. 手机 GitHub App 没有 Run workflow 按钮：用手机浏览器开 github.com（找不到按钮就切「桌面版网站」）。

- **量化系统**在 daily.yml 里先于报告运行（`continue-on-error`，失败时分页沿用网站上一份，页头数据核对显示「量化」的提醒，不会阻止报告发布）。个股数据约 2,250 只 × 5 年存在 `量化/data/`（不进仓库），靠 `actions/cache` 在每天之间保存；缓存不见了（7 天没用或被清）会整份重下，约多 5–10 分钟。

### 接力定时器（2026-12-02 加入）
GitHub 自己的定时触发（cron）2026-11-27 起常晚 5–13 小时、有时完全不触发，但「Run workflow」都是马上跑。所以 `.github/workflows/relay.yml` 一直接力：每一棒跑约 5 小时 40 分，每分钟看 `.github/relay.py` 的 `SCHEDULE`，到时间、而且那个工作流还没跑过，就用内建的 GITHUB_TOKEN 按它的 Run workflow（带 `source=timer`，工作流把它当成排程，不会像手动那样强制发送）；结束前按自己的 Run workflow 交棒。原本的 cron 保留当后备；relay.yml 的 cron（每 4 小时）只在接力断掉时重新起跑。不用外部服务、不用个人 token（用户不要 cron-job.org）。改排程时间要改 `SCHEDULE`（时区写在每一行，美股相关的用美东）。本机看会做什么：`python .github/relay.py --dry-run`。Actions 页面「接力定时器」应该一直有一个在跑；如果没有，按它的 Run workflow 重新起跑。

**出错提醒（看门狗，2026-12-08 用户要求「GitHub 没自动更新时要知道、错误信息要看得懂」）**：`.github/watchdog.py`，由本仓库的接力定时器每分钟调用（每 5 分钟真正查一次），看 **5 个仓库**（这里 + daily-stock-brief + c9-dashboard + public-mutual-dashboard + luk-screener（2026-12-08 加，收盘版 09:00 / 盘前版 21:00 马来西亚时间，都在 screener.yml，运行名称结尾是 mode），都是公开仓库，用内建 GITHUB_TOKEN 读）的运行：🚨 红色失败、⚠️ 绿色但「失败也继续」的步骤出错（例如 Telegram 没发出，`等 Yahoo 日线更新` 不算）、⏰ `DEADLINES` 时间到了还没有成功的运行、⛔ 其他仓库的接力定时器连续约 15 分钟没在跑、✅ 恢复。Telegram 文字是规则写好的（`HINTS`：错误关键字 → 可能原因 + 怎么做），附错误最后几行（读 job log，对到出错的那一步；读不到就只给链接）和两个按钮（看完整错误 / 重新跑 = 工作流页面）。同一工作流同一步同一天只提醒一次；记忆只在一棒里（约 5 小时 40 分），换棒后最多重复一次。用 relay.yml 的 TELEGRAM_* secrets。加网站或工作流要改 `REPOS` / `DEADLINES`。本机测试：`python .github/watchdog.py --test [运行 id]`（没有 TELEGRAM_* 就只印出来；没有 GITHUB_TOKEN 读不到 log）。限制：jlaw 自己的接力停了时看门狗也停（relay.yml 的 cron 后备每 4 小时重新起跑）。

## 3. 用户的规则（一定要遵守）

1. **改动先给用户看本地 HTML 预览，用户说「同意推送」才推送到 GitHub。** 每一次都要问，上一次的同意不算这次的。
2. **不用 AI 生成报告内容**（用户选了免费、规则整理）。新闻只显示原标题和来源；「为什么」是新闻配对，要写明「相关新闻，不是因果分析」，找不到就照实写。
3. **数据要交叉核对**（Yahoo vs TradingView vs 其他来源），核对结果显示在页头「数据核对」。不确定的东西不要写成事实。
4. 给用户的成品输出做成**本地 HTML 文件**。
5. GitHub 操作用 `git push`（Git Credential Manager 已登录）或内置浏览器里已登录的 github.com；**不要安装或要求登录 gh CLI**。
6. 用户的 `D:\AI\Claude AI` 里有私人投资资料，**只推这个仓库的文件**。
7. 本机 git 没有设置身份，提交时用：`git -c user.name=jlaw-report -c user.email=noreply@example.com commit ...`

## 4. 在本机修改和预览

```
python tools/jlaw_daily_report.py . --no-open               # 生成 每日报告/YYYY-MM-DD.html（不发布）
python tools/jlaw_daily_report.py . --no-open --weekday     # 强制平日版（--weekend 强制周末版）
python tools/<模块>.py .                                    # 单独跑一个模块
```
- Windows 终端要加 `PYTHONIOENCODING=utf-8`，否则中文输出会报错。
- 预览：`.claude/launch.json`（在 `D:\AI\Claude AI`）有 `jlaw-report-preview`，端口 8767，目录是 `jlaw-daily-report/每日报告`。把生成的报告复制成 `每日报告/预览_xxx.html` 给用户看。
- 预览「风险计算」分页时可用环境变量 `RISK_URL=risk-calc.html`（把计算器复制到 `每日报告/`）。
- 用户要网站**马上**更新时（不等排程）：先 `git pull`，再跑 `python tools/jlaw_daily_report.py . --no-open --weekday --publish docs --strict`，然后
  `git add -A docs 大盘报告 每日选股 每周展望 业绩估值/cache 新闻 Luk选股 早报` 加上改过的程序，提交并推送。
- 推送前把本机测试产生的数据还原（`git checkout -- <数据文件夹>`，删掉测试生成的新文件），只提交需要的。

### 仓库里的数据（机器人每天提交）
`大盘报告/大盘历史.csv`、`行业历史.csv`、`信用历史.csv`（每家固定追踪同一只债券）、`每日选股/*.csv|md`、`Luk选股/*.json`（标「新上榜」用）、`新闻/*_daily.json` 和 `week_*.json`（本周重大事件逐日累加用）、`早报/*.json` 和 `_sent.txt` / `_premarket_sent.txt`（避免重复发送）、`业绩估值/cache/`、`每周展望/`。
各模块的 HTML 不进仓库（`.gitignore`），只有 `docs/` 里的网站。

## 5. 已知的坑

- **2026-11-17 网站「没更新」**（看过 Actions log）：22:30 那次数据是新的（RS 2026-11-17），但业绩与估值的「公司数据」只取到不到 70%（严重问题），`--strict` 挡住了整个网站。现在业绩与估值有严重问题时只有这一页沿用上一份、问题降成提醒，其他照常发布。01:23 UTC 手动重跑成功，但那时 Yahoo 日线又暂时没有 11-17 那一根（量化 log：SPY 最新 2026-11-16；Yahoo 美东晚上 8 点左右会这样），大盘、量化、选股、主题雷达全部用了 11-16 的数据。修法：daily.yml 第一步 `tools/wait_data.py`（抽查 6 只股票「日线最后一根日期」对「meta.regularMarketTime 日期」，不一致每 5 分钟再查，最多 60 分钟，之后照样继续）；生成报告失败自动等 10 分钟再跑一次；job timeout 改 120 分钟。**重跑旧的失败 run（Re-run）会用旧版的 daily.yml 和旧的代码，推送时也常被拒；要补跑请用 Actions → 每日报告 → Run workflow。**
- **Yahoo 收盘后一段时间，日线可能还没有当天那一根**，但 `meta.regularMarketPrice` 已是当天收盘 → `morning_brief.daily_moves()` 已处理；新模块也要注意。
- **早报的数字用 TradingView**（指数、行业 ETF、`TVC:US10Y` / `TVC:VIX` / `TVC:DXY` / `NYMEX:CL1!` / `COMEX:GC1!`，期货按结算价），Yahoo 只用来核对指数（相差 >0.15 个百分点会在数据核对提醒）。用户在 TradingView 看到的是同一个数字。
- **早报「为什么」只能用当天的新闻**（上一个交易日美东 16:00 之后发布的）；以前连前一天的新闻也读，大涨日会出现前一天「大跌」的标题。个股异动的新闻可以多看一天（公司常在前一天收盘后公布业绩）。
- **经济数据的实际值**：Forex Factory 免费日历只有预期和前值。非农、失业率、平均时薪、CPI、PPI 的实际值来自 `tools/bls.py`（美国劳工统计局免费 API v1，一次请求、缓存 6 小时，每天限 25 次），早报和本周重大事件都会显示「实际 / 预期 / 高于或低于预期」。**不要把预期值写得像实际值**（用户曾以为 65K 是非农实际值，其实是预期；实际是 +165K）。
- **早报逐项交叉核对**：`tools/brief_check.py` 每天把早报的每个数字用第二来源再算一次（TradingView ↔ Yahoo、BLS ↔ 新闻、业绩日期），结果存在 `早报/<日期>.json` 的 `crosscheck`，摘要在页头「数据核对」。期货（油、金）TradingView 用结算价、Yahoo 用最后成交价，所以核对的是前一天结算价是否一致。
- **其他经济数据的实际值（2026-11-13）**：BLS 没有的（每周首次申领失业金是劳工部公布的、ISM、零售、GDP、PCE、密歇根信心、房屋…）用 `tools/tv_calendar.py`（TradingView 经济日历公开接口 `economic-calendar.tradingview.com/events`，要 Origin 头，缓存 20 分钟 `新闻/_tvcal_*.json`）。`bls.actual()` 先用 BLS、没有再用 TradingView，回传带 `source`；页面在实际值旁写来源，前值被修正时写「修正为 …」。`MAP` 是 Forex Factory 标题 → TradingView 标题，新数据要加在这里。核对（`brief_check.check_bls`）：BLS 有的对 TradingView（要一样）；只有 TradingView 的对当天新闻里的数字。劳工部官网 dol.gov 会挡程序（403），`oui.doleta.gov` 的 XML 落后约 3 周，都不能用。2026-11-12 申领失业金 200K（预期 195K、前值修正为 191K）已对过 Reuters / ABC。
- **周末版**（`tools/weekend_brief.py`，2026-11-09 加入）：周日 UTC 23:30 的周末运行里产生（期货美东周日 18:00 开盘后），内容是周末新闻（周五收盘后）、周日晚期货、上周涨跌（周五对周五）、下周经济日历和大公司业绩；网站「早报」分页周末换成这份，Telegram 用 `telegram_send.py --weekend` 发（记录在 `早报/_weekend_sent.txt`）。本机测试：`python tools/weekend_brief.py . --force --asof <某个周日>`。TradingView 的 `Perf.W` 是最近 7 天、不一定是周五对周五，不要拿来当「上周」。
- 新闻挑选会排除纯政治新闻（`POLITICS_RX`：调查、选举、议员…），除非标题同时讲到关税、利率、油价、战争等（`POLICY_RX`）。
- Telegram 一则信息最多 4,096 字，`telegram_send.split()` 会在段落之间切成几则。
- **Telegram 排版（2026-12-07 改版）**：早报、周末版、盘前提醒、盘中买点提醒都用 `tools/tg_style.py`：最上面一行写大盘灯号 / 结论；段落用 `tg.section()`（细分隔线 + 粗体标题）；新闻标题用 `tg.news()` 截短并写「· N 家」；长名单用 `tg.fold()`（先显示几行，其余收进 Telegram 可展开的 `<blockquote expandable>`），Luk 名单整段 `tg.box()`；网站链接改成信息下面的按钮（JSON 的 `buttons`，`telegram_send.py` 加在最后一则的 `reply_markup`；盘中提醒自己发，也加）。网站「早报」分页由同一份文字转成（`morning_brief.web_html()` 会去掉分隔线、展开框、页尾，「↳」行接在上一项后面），改 Telegram 排版时要一起看网站。盘前「等 2 小时买点」按种类分组，规则只写一次。
- **所有股票代码都要链接到 TradingView 图表**（`https://www.tradingview.com/chart/?symbol=交易所:代码`），网站和 Telegram 都一样；交易所从 TradingView 选股器结果的 `s` 字段（如 `NASDAQ:AMD`）或业绩估值 JSON 的 `exchange` 取。共用的 `tools/rs_rating.py` `tv_link(sym, rs=None, ex=None)`（交易所查不到就只用代码，TradingView 也认得）；2026-11-08 已把综合名单、量化分页 / 完整报告、Luk「一眼看懂」、每日选股「新进入就绪名单」、业绩与估值的摘要都改成链接。新加名单一律用它。
- **TradingView 债券选股器（`scanner.tradingview.com/bond/scan`）2026-11-12 起不理会请求内容**（筛选、指定代码、range 全部无效，只回传固定的 10 只欧洲债券）。2026-11-18 起「信用市场」改用 `tools/tv_quote.py`：TradingView 图表页用的公开 websocket（`wss://data.tradingview.com/socket.io/websocket`，不用登录，要 `pip install websocket-client`，daily.yml 已装），按代码直接取报价。每家固定的债券和代码在 `market_regime.BOND_TICKERS`（主来源 FINRA 美国成交价、延迟约 4 小时；第二来源德国 FWB / GETTEX；CoreWeave 是 RegS 债只有德国报价）。到期收益率自己用价格、票息、到期日算（`tv_quote.ytm()`，和 TradingView 给的差 ≤0.01 个百分点）。核对：两个交易所的收益率差 ≤30 基点（高收益债 ≤ 收益率 5%）、自算 vs TradingView 收益率 ≤0.15。选股器恢复的话 `pick_bond()` 仍会先用；websocket 也取不到时沿用 `信用历史.csv` 最近一天并红字说明。换债券要改 `BOND_TICKERS`（代码用 `symbol-search.tradingview.com/symbol_search/v3/?text=<债券名>&search_type=bond` 查）。
- **FRED（ICE BofA 利差）在本机和 GitHub 都连不上**，大盘报告的信用市场改用 HYG / IEF 走势；数据核对会显示这项提醒。
- **CNN 恐惧贪婪指数**是 CNN 网页用的接口，不是公开 API；GitHub 上目前取得到。
- **Forex Factory 日历**有调用次数限制，缓存 3 小时（`新闻/_calendar_*.json`，不进仓库）。周六取「下周」、周日起「本周」已是新一周。
- **用 bash heredoc 写 Python 时，`\b` 会变成退格字符**，正则就坏了。改代码请用编辑工具，或写好检查 `"\x08" not in s`。
- TradingView 选股器（`scanner.tradingview.com/{america,bond,global}/scan`）是公开接口；债券用 `bond`，美债收益率用 `global` 的 `TVC:US10Y` 等。
- `每日选股`、`Luk选股` 的文件名用运行当天的日期；GitHub 在 UTC 22:30 跑，日期等于美股交易日。在马来西亚本机跑会是下一天，属正常。

## 6. 回测（`回测/`）

- `download.py`：TradingView 股票池 + Yahoo 5 年日线（存 `回测/cache/`，不进仓库）
- `backtest.py`：直接调用 `tools/jlaw_daily_screen.py` 的 `analyse()`（和网站同一份代码），逐日重跑并模拟交易；Stage、Luk 名单算上榜后 5 / 10 / 20 天报酬
- `report.py` + `conclusions.json`：生成 `回测报告.html`
- 运行：`python 回测/download.py` → `python 回测/backtest.py` → `python 回测/report.py`（全部约 15 分钟）
- **K线形态回测（`回测/K线形态/`）**：2026-11-06 先用 5 年数据（`回测/cache`），**2026-11-07 改用 20 年数据**（`回测/download20.py` → `回测/cache20`，2005 起，不进仓库；`cd 回测/K线形态 && bash run20.sh`，环境变量 `BT_TAG=20`，输出文件名都带 20，例如 `stats20.json`、`stats220.json`（第二批）、`stats320.json`（经典图形）、`stats420.json`（Order Block））。说明和完整结果表在 `回测/K线形态/README.md`（由用户本机 `回测/K线形态/gen_readme.py` 生成）。**20 年里没有一个形态过「有效」**（评级规则：20 天超额 ≥0.25、60 天 ≥0.4、t ≥2、≥70% 年份方向对），5 年版的「有效」都是那几年的运气。`tools/market_regime.py` 的 `bt_note()` 显示「K线形态回测提示」（固定文字，已改成 20 年数字；重跑回测后要人工同步）。`量化/combined.py` 2026-12-24 起不再用K线形态（用户决定拿掉）。用户的持仓清单不放进这个公开仓库。
- **进场 / 止损 / 离场回测（`回测/K线形态/exit_bt.py`，BT_TAG=20 → `exit_bt20.json`）**：逐笔模拟。20 年结论：最稳 = 放量突破 50 日高点（个股升势 + SPY 在 200 天线上）+ 收盘跌 15% 才卖 + 拿 60 天（逐笔比 SPY 多 +0.55%，账户回测 2006–2015、2016–2026 两段都赢 SPY）；紧止损、20 日线跟踪、2R 卖 1/3、拿 20 天都较差；长下影只在几次大恐慌后有效。J Law META 回调（`回测/meta_sig.py` + `meta_exit.py`）用原版卖法 ≈ SPY，改 8% 止损逐笔略好但放进账户输给 SPY。账户回测 `system_bt.py` 和总结页在用户本机（`交易系统总结.html`）。
- **写给用户的 % 一定要说清楚是跟什么比**（同一天全部股票平均？同期 SPY？还是股价本身涨跌？），并附「每投入 $1 万约多少钱」。用户 2026-11-07 反映看不懂没说明的 %。
- **META + RS 最佳系统的后续（2026-11-08）**：`回测/meta_more.py`（同一批进场多测几种卖法 + 跟 QQQ 比）、`回测/K线形态/variants_qqq.py`（账户回测，`system_bt.run(base="SPY"|"QQQ"|"QQQ_T")`，`_T` = SPY 跌破 200 天线时闲钱拿现金）。结论：2006–2026 一直拿 QQQ 每年 14.4%（价格不含股息）；原版钱放 QQQ 15.2% 只勉强赢；**唯一有用的改进 = SPY 站上 200 天线才开新仓 → 19.3%**（回撤 −54% 同 QQQ；闲钱也择时 → 14.6%、回撤 −39%）；放宽止损、RS 高先买、RS≥95、50 天线续拿都没更好；超额主要来自 2020/2024/2025。
- **财报（2026-11-08）**：`回测/earn_fetch.py`（yfinance 历史财报日，约 24 年）→ `earn_test.py` → `K线形态/earn_acct.py`。⭐ 版本照拿过财报每年 19.3%，财报前一天全卖 16.2%，「14 天内有财报不买」18.4%；提前卖没有减少最大回落。所以 A0 名单不因财报提前卖。
- 2026-11 的结论：J Law META / VCP 只有约 +0.1R 的薄优势（只在 5R 目标卖法下），均线移动止损略亏，2026 年转负；Stage 名单没有优势；Luk 名单平均跑赢 SPY 约 0.5%（20 天）但靠少数大赢家；有幸存者偏差。

## 6b. 量化系统（`量化/`，2026-11-06 加入）

- `run.py` 依次运行：`fetch_data.py`（ETF/VIX 1998 起、TradingView 股票池、Yahoo 个股日线增量更新，发现拆股整只重下，写 `data/checks.json`）→ `quant_lab.py`（8 信号市场状态分 + 择时/杠杆/轮动/组合回测，2003 起）→ `signals.py`（个股进出场规则回测约 27 万笔 + 今日信号）→ `oversold.py`（深跌前强势股之后的表现）→ `build_report.py` + `trade_section.py`（完整报告 `data/量化系统.html`）→ 写 `data/tab.html`、`data/summary.json`。分页和完整报告最上面是白话版「今天怎么做」（`simple.py`：红黄绿灯 + 4 个问答 + 3 条规则），研究和回测折叠在完整报告下面。用户看不懂术语，新内容先用白话写结论。
- `jlaw_daily_report.py`：`quant_tab()` 读 `tab.html`（36 小时内的才用），`publish()` 把完整报告复制成 `docs/quant.html`，`quant_checks()` 把量化的数据核对加到页头（一律不算严重）。
- 结论（2026-11）：状态分预测风险不预测涨幅；最佳个股规则 = 动量 Top100 + 52 周新高放量突破 + 跌破 50 日线 / 3×ATR 出场（约 +0.25R/笔，胜率约 31%）；20 日线出场太紧；弱市（宽度 <40%）新买的胜率反而最高；个股回测只有约 3 年且有幸存者偏差。
- **私人持仓**：`signals.py` 只在设置环境变量 `QUANT_HOLDINGS`（本机 Portfolio Dashboard 的 `_engine` 文件夹）时读持仓，GitHub 上不设置，公开网站不会有持仓；代码里也不要写死用户的持股代号。本机私人版：设 `QUANT_HOLDINGS` 和 `QUANT_OUT`（输出到仓库外）后跑 `python 量化/run.py`。
- 本机运行要 `pip install yfinance pandas numpy`；第一次没有 `量化/data/stocks/` 会下载约 2,250 只（约 5–10 分钟）。

## 6c. 多时间框架买卖点（`回测/mtf/`，2026-11-10）

- 研究：`research21.py`（21 年日线 / 周线：A0、META、放量突破 50 日高 BRK、C9 × 买进 D0/D1/D2/+周线 × 卖出 X0/20 天线/50 天线/10 周线）、`mtf_bt.py` + `mtf_exit_bt.py`（3 年 1 / 2 / 4 小时，Yahoo 60 分钟线只有约 3 年，2 / 4 小时由 60 分钟合成）、`c9_rules.py`（C9 课程规则的程序版）、`report_mtf.py` → `多时间框架研究报告.html`、`make_charts.py` → 图例 `docs/img/mtf/*.png`。数据缓存（`cache60/`、pkl）不进仓库；日线缓存和信号读仓库旁边的 `回测/`（`cache20`、`jlaw_sig20.pkl`、`meta_trades20_rs.pkl`）。
- **结论**：小周期用来「买」、不要用来「卖」。最好的是 **2 小时**：BRK 用「当天第一根 2 小时K线高点被收盘突破」（3 年每笔比 SPY +1.27% vs 次日开盘 +0.91%）；A0 用「2 小时收盘重新站上 20 EMA」（+4.82% vs +3.78%，样本小、不显著）。等确认其实是过滤器：同一批信号买得更贵约 1–2%，但避开一半以上会亏的信号。小周期移动止损会砍掉赢家（全部系统变差）；日线 20 天线也太紧。META（全部）和 C9 程序版 21 年都没赢 SPY。
- **数据坑**：Yahoo 有些股票的 60 分钟数据是别的证券（BNY、B、MOD、RGR、SUPN），所以回测只用「60 分钟最后一根收盘和日线收盘差 ≤2%」的日子。
- **网站 / Telegram**：每日选股 A0 的买法改成「5 天内等 2 小时收盘站上 20 EMA」（不方便看盘照旧次日开盘买）；新增「A3. 放量突破 50 日高 · 等 2 小时买点」（`brk_signal()`，SPY 在 200 天线上才出）；`save_pending()` 把 A0（SPY 在 200 天线上时）和 A3 写进 `每日选股/pending.json`（5 个交易日后移除）；`tools/intraday_alerts.py` 盘中检查并发提醒（`--dry-run --force-date --force-time --pending` 可重播过去某天测试）；盘前提醒列出「今天等 2 小时买点」。回测数字在 `jlaw_daily_screen.py` 的 `MTF_BT`。

## 6d. 即将突破 · 等放量（2026-11-13）

- **回测**：`回测/K线形态/prebrk_bt.py`（20 年日线）、`prebrk_60.py`（3 年 60 分钟，读 `回测/mtf/cache60`），结果 `prebrk_bt20.json`、`prebrk60.json`、`即将突破回测.html`。结论：名单股「盘中穿过突破价 + 累计成交量 ≥ 平常同一时间的 2 倍」提醒到了就买，3 年每笔比同期 SPY +0.71%（1,066 笔，t = 1.2，**还不算可靠**）；同期 A3 +0.38%、收盘确认后第二天买 +0.04%。20 年近似版 +1.45% 偏乐观（用了全天量）。不看量一穿过就买只有 +0.14%（假突破 −0.73%）。约 36% 的提醒当天收盘跌回突破价下。
- **网站**：每日选股「A4. 即将突破 · 等放量」（`prebrk_signal()`，条件和回测一样：升势、离 50 日高 0–5%、近 10 天振幅 < 之前 30 天 80%、近 5 天量 < 50 日均量；SPY 在 200 天线上才列；按 RS 取前 `PRE_SHOW`=20 只）。回测数字在 `PRE_BT` 常数，重跑后人工同步。网站股票池（Stage 2 + 日均成交额 ≥1 亿）比回测窄，弱市时名单会很短。
- **提醒**：`save_pending(…, pre)` 把名单写进 `pending.json`（kind = `PRE`；2026-12-24 起和回测一样：上名单那天的突破价固定、等 5 个交易日，已提醒过的不再提醒）；`intraday_alerts.check_pre()` 用已收完的 60 分钟K线检查，Telegram 用 🚀 标示；盘前提醒列出名单和突破价。用 `--dry-run --force-date --force-time --pending` 重播 GDDY 10-30、ELF 10-15、MKTX 10-22 和回测一致。第一次真实触发还没验证。
- **主题雷达研究**（另一个 session 做的，`回测/主题/主题雷达研究.html`）：价格指标无法提前 2–3 年看到主题，只有 RS 类指标有 6–12 个月的小优势。还没放进网站，`回测/主题/` 也还没提交。

## 6d. 主题雷达（`tools/theme_radar.py` + `回测/主题/`，2026-11-13）

- **研究（`回测/主题/`）**：`download_extra.py`（主题 ETF、ADR 日线 → `cache_extra/`）→ `build_indicators.py`（每月行业组 4 项指标：组 RS 排名、52 周新高比例、Stage 2 比例、RS≥90 成员比例）→ `analyze.py`（信号回测）→ `check_sources.py`（逐个实际抓取价格以外的数据来源）→ `crosscheck.py` → `report.py` 生成 `主题雷达研究.html`（发布成 `docs/theme_research.html`，是手动复制的静态文件，重跑研究后要再复制一次）。`now.py` 是研究阶段的本机版「主题现况」，网站用的是 `tools/theme_radar.py`。日线读仓库旁边的 `回测/cache20`；`data/`、`cache_extra/` 不进仓库。
- **结论**：没有价格数据能提前 2–3 年看到主题（之后 24 个月最强 5% 的组，起涨时综合分在第 52 百分位）。行业组「第一次进前 10%」之后 24 个月比全部股票平均 −1.3%，每年约 20 次、只有 12% 变成大主题（随便挑 11%）。只有 RS 类指标有 6–12 个月的小优势（组 RS 前 10% → 12 个月 +4.7%）；52 周新高比例、Stage 2 比例在前 10% 之后 24 个月反而输。所有 % 是比「全部股票等权平均」（幸存者偏差让它每年比 SPY 多约 7 个百分点），不是比 SPY。事后挑的主题篮子信号来得早，但那是事后挑股，不能当回报。
- **网站分页**：`theme_radar.py` 用量化股票池（`量化/data/stocks`）算行业组门槛，Yahoo 抓 85 个 ETF（`ETFS`，固定清单，加主题就加在这里）5 年日线，状态规则写在文件开头；★ = ETF 前十大持股（Yahoo `topHoldings`）或行业组成员里 RS ≥ 90 且 Stage 2，排除 `每日选股/deals.json`。**★ 条件没有单独回测过，页面已写明；不要把「刚转强 / 接近中」写成预测。**`BT` 常数是回测数字，重跑回测要人工同步。核对（进页头「数据核对」，都不算严重）：ETF 数量、ETF 最新收盘 vs TradingView、这里算的 RS vs `rs_rating.json`（同一天应完全一样）、持股取到几个。失败或周末时 `theme_tab()` 沿用网站上一份。
- **大盘报告里的「主题动向」小结**（用户 2026-11-13 要求）：`theme_radar.summary_fragment()` 输出 `fragment`，`jlaw_daily_report.theme_part()` 接在 `<!--POS-->` 记号后（大资金后面、行业前面，要在 `pos_part()` 之前调用），带 `<!--THEME-->` 记号；链接用页面的 `show('t-theme')` 跳到主题雷达分页。
- 价格以外的数据（SEC 资本开支、S-1 数量、Federal Register、USAspending、SPDR ETF 份额等）都验证过能免费取得，但没有足够历史可回测，**还没有放进网站**；要加的话只能当背景资料。

## 6e. 模拟交易（`tools/paper_trade.py`，2026-12-07 加入，2026-12-10 改成 ⭐ 最终答案）

- 用户要求：$2,000 模拟账户，从 2026-12-07 开始，看推荐给用户的系统在真实行情里的表现；期间可以延长。**期间和本金在 `模拟交易/config.json`**（`start` / `end` / `capital`，预设 end 2027-03-31；要延长只改 `end`）。
- **2026-12-10 用户指出第一版没照推荐的系统**（第一版用盘中提醒价、最终灯号、风险仓位、闲钱放现金）。现在**完全照用户本机「交易系统总结」的 ⭐ 最终答案**：开始那天开盘全买 QQQM，闲钱一直放 QQQM；A0 名单（每日选股 md 的 A0 段）在名单那天 SPY 在 200 天线上面时，下一个交易日开盘买，每只净值 12.5%、最多 8 只，钱从 QQQM 卖；−12% 保护单（盘中碰到 / 开盘已低于）；收盘跌 8% → 下一个开盘卖；否则第 60 个交易日收盘卖；卖的钱回 QQQM；不用可选的 3R 保本。对比全拿 QQQM 和 SPY。不再接盘中提醒（`intraday_alerts.py` 不调用它），不再用 light.json / fills.json。
- **名单日期**：`每日选股/<日期>.md` 的文件名是「跑报告那天」，手动补跑会晚一天（例：`2026-12-01.md` 是 11-30 收盘），所以用页头「大盘报告日期」当数据日期；同一数据日期有两份时用文件名较晚的。那天没有名单（报告没跑，例如 11-17、12-01）→ 下一个开盘不买，记在「每天做了什么」。
- `update()` 每天在报告里（step `paper`，在每日选股之后、早报之前）用 Yahoo 日线从头重算，写 `模拟交易/state.json`，分页「今天怎么做 → 模拟交易」（`tab.html`，不进仓库），早报 Telegram 加「💼 模拟账户」一段（`telegram_lines()`，含「📌 今晚开盘」要买 / 卖什么）。
- **核对**（进页头数据核对，不算严重）：名单收盘价 vs Yahoo 同一天收盘 ≤0.3%（确认名单日期）；名单写的 SPY 200 天线 vs 自己用 Yahoo 算；QQQM / SPY / 持股收盘 Yahoo vs TradingView ≤1%。
- **日期和订单记录（2026-12-11 用户要求「要写哪天更新」「要看到几时买、几时卖，之后可以回头看」）**：分页最上面蓝框写数据日期（美股哪天收盘）、更新时间（GMT+8）。`simulate()` 的 `od()` 把每一笔买卖（含 QQQM 换钱，开盘 / 盘中 / 收盘）记进 `orders`；`update()` 存成 `模拟交易/orders.json` 和 `orders.csv`（进仓库，Excel 可开），每笔带「第一次记录」时间 `rec`（沿用之前记下的）。每天从头重算后和之前记下的比（价差 >0.5% 或股数不同、或旧的不见了）→ 页头数据核对「订单记录」提醒（不算严重）。网页「🧾 订单记录」按日子分组、可选月份、可隐藏 QQQM 行，链接到 GitHub 的 CSV。
- 2026-12-10 结果：12-04、12-07、12-08、12-09 名单都写 SPY 在 200 天线下 → 没买，账户 = QQQM。参考重播（同规则从 11-10 开始）买了 RXO、RVTY、ICLR、CRL、ETSY、ORKA、U、BTSG，ETSY、ORKA 被 −8% 卖，到 12-09 账户 −0.4% vs QQQM −2.8%；ETSY / ORKA 卖出已对日线人工核对。

## 7. 待办 / 还没验证

- 主题雷达（2026-11-13 加入）只在本机跑过，第一次 GitHub 运行后要检查 Actions 记录和页头数据核对（Yahoo 在 GitHub 上抓 85 个 ETF + 持股有没有被限流）。
- 周末版「下周看点」的经济日历只在周六测过（取不到），周日的真实运行还要看结果。
- 盘中买点提醒（2026-11-10 加入）只用过去的日子重播测试过，第一次真正在交易时段运行后要检查 Actions 记录。
- FRED 利差取不到，可考虑其他免费来源。
- 「大资金在哪里买卖」「财报前的期权」（2026-11-11 加入）只在本机跑过；第一次 GitHub 运行后要看页头数据核对，确认 CFTC 官网、CBOE、Yahoo 期权链在 GitHub 上取得到。这两部分目前只在网站，没有放进 Telegram（用户要求再加）。
- 被收购股票的判断是规则（跳涨后股价钉住），偶尔可能误判；新出现的名字最好上网确认一次。
- 回测建议的改进还没测：分批止盈（2–3R 先卖一半）、只做 RS 最强的前几名、要求热门产业组。

## 8. 2026-12-24 规则核对（8 个 agent 逐页、逐条规则对代码和来源）之后的修正

用户要求「确认筛选条件和规则都对、要交叉核对」。核对结果和改版方案在用户本机 `每日报告/网站检查与改版方案_2026-12-24.html`。用户决定：D1 拿掉K线形态、D2 量化分页以后移到「回测」页（灯号照样进最终灯号）、D3 A0 不算「业绩/催化剂」、D4 Luk 维持 2025-02 公布的设置但加回 ADR。

- **日线缺一天（最重要）**：2026-12-23 Yahoo 整个市场缺 12-22 那一根，A0 少了 2 只、止损价偏了、模拟交易跳过一天，页面没有任何提醒。现在 `common.missing_sessions()`（纽交所假日用规则算，`nyse_holidays()`；临时休市加在 `ADHOC_CLOSED`）检查最近 15 天：`wait_data.py`（等）、`jlaw_daily_screen.py`（重取；SPY 缺或 ≥5% 股票缺同一天 → 等 `GAP_WAIT_TRIES`×`GAP_WAIT_SEC` 再取，还是缺 → **严重问题**，`--strict` 时网站保留上一份）、`market_regime.py`（SPY / QQQ，严重）、`paper_trade.py`（提醒）。每日选股的核对现在进页头（`scr`）。本机测试想快一点：`GAP_WAIT_TRIES=0`。
- **大盘历史.csv** 同一天重跑会改写那一行（以前只加不改，早跑的错数字一直留着）。12-02、12-15 两行已按当天 md 修正。
- **综合名单**：VCP「就绪」不再算买点（J Law：带量突破才买）；VCP 观察和每日选股同条件（拿掉多出来的止损 ≤8%）；页面写出没列出的股票和「要小心」总数；仓位写明各系统自己的规则。
- **每日选股**：VCP 突破点固定为「前 40 天（不含最近 2 天）最高价」（以前收盘一超过就改成新高，「刚突破 / 已远离」永远不出现）；A0 只算回测有的 7 项优势（`n_bt`），没列入的写在表下面；A0 最多 8 只；`BEST_BT.dn_ex` = −0.02；动能日是 3 日涨幅时写「3 日」。
- **量化**：SPY / QQQ 对 200 / 50 日线改用没除息调整的价格（`data/macro_raw.pkl`，和网站其他地方、A0 回测一致；回报仍用调整价）；状态分分组改左闭右开（刚好 75 分 = 进攻）；`oversold.py` 的 `stack()` 在新版 pandas 不丢空值会算出 0%，已改并加笔数检查；固定句子改成按当天数值写。
- **Luk**：`type` 改 `stock + dr`（含 ADR；ADR 不在 RS 股票池）。
- **主题雷达**：「已连续」不再把今天算一个月；`BT.per_year / big` 改用组 RS 排名的数字（16 次、14%）。

## 9. 2026-12-24 改版：外观、清理、「回测」分页（方案第 2–4 节）

- **外壳搬到两个文件**：`tools/site.css`、`tools/site.js`（`jlaw_daily_report.py` 原样读进 `<style>` / `<script>`，不用再把大括号写成两个）。各模块仍是内联样式，`site.css` 用属性选择器把它们拉成同一套（一种卡片、一种表头、标题左边一条线、灰字不低于 12px）。
- **页头**：标题那一段（`.hd`）会卷走，只有最终灯号 + 5 个大分页（`.nav`，id `nav`）固定；手机上大分页平分一行、不显示小字。小分页一排右边有渐隐 = 还可以往右滑。
- **5 大类**（`GROUPS`）：今天怎么做 / 大盘（大盘报告、每周展望）/ 选股 / 新闻·业绩 / **回测（回测总览、量化系统）**。量化系统搬到「回测」，它的灯照样进最终灯号。
- **每个分页最上面的重点数字**：`kpi_tiles()`，只用这次算出来的数字（`<!--KP-->` 记号，沿用上一份时会先删旧的再放新的）；每格都写跟什么比。`market_regime.py` 的 JSON 多了 `spy` / `qqq`（收盘、200 天线、当日涨跌）。
- **长说明自动收起来**：`tidy()` 把小灰字超过 90 字的 `<p>` 和卡片底部灰色说明栏包进 `<details class="fold">`（`data-tidy` 记号防止重复）。新模块的固定说明照旧写小灰字就会被收起来。
- **表格**：`site.js` 把 ≥6 栏的表加 `wide`（手机上横向滑、第一栏固定、两边阴影 = 还有内容），没有滚动外框的自动包一层；「行业」栏在手机上隐藏。
- **数据日期**（`.asof`）仍然每段都有，改成一行小灰字。
- **清理**：红灯只在页头说一次（综合名单、每日选股、大盘报告都不再重复）；综合名单拿掉每行一样的「怎么做」栏，改成每组一句；每日选股的段落改编号 1–9（网页上；`每日选股/*.md` 仍是 A0 / A1…，**模拟交易靠 md 的 `## A0.` 取名单，不要改 md 的标题**；「A0」这个名字在网站、Telegram、模拟交易继续用），Stage 两个名单整段收起来；大资金的 CTA 只写最近一个翻转价、模型表收起来；新闻分页平日今天的新闻排前面，本周最重大的新闻先显示 5 条；财报期权没有数据时只占一行。
- **「回测」分页**：`tools/backtest_tab.py`。数字不另外抄：A0 / 放量突破 / 即将突破读 `jlaw_daily_screen.py` 的常数，主题雷达读 `theme_radar.BT`，量化读 `量化/data/signals.json`，模拟交易读 `模拟交易/state.json`；选股回测、K线形态是 `FIXED` 里的固定结论（重跑后人工同步）。`CHECKS` 是规则核对记录，每做一次加一行。完整报告是 `docs/` 的静态文件：`bt_screen.html`（来自用户本机 `回测/回测报告.html`）、`bt_prebrk.html`、`bt_mtf.html`（图片路径改成 `img/mtf/`）；重跑后要再复制一次。**用户本机的「交易系统总结」是私人的，不发布。**
- 还没验证：手机上「风险计算」的 iframe 宽度（无头浏览器模拟不准，要在真手机看）；周末版在新外观下的样子（周末沿用的分页没有重点数字，属正常）。

**仅供学习，不构成投资建议。**
