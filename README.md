# Douyin Pro Skill — 双引擎抖音操盘手 Agent Skill

> **官方免费 `douyin-open-cli 1.0.6` 基底 + BeatAPI 317 个抖音商业数据接口按需增强**
> 零外部 Python 依赖 · 零门槛免费起跑 · 费用逐笔透明 · 写操作硬性防误发
>
> **Dual-Engine Douyin Operator Toolkit for AI Agents** (Claude Code / Codex / Antigravity / WorkBuddy). Free official `douyin-open-cli 1.0.6` at the base, seamlessly upgraded on demand with 317 commercial Douyin endpoints via [BeatAPI](https://beatapi.io). Zero third-party Python dependencies.

---

## 为什么需要双引擎？（纯官方 CLI vs `douyin-pro-skill` 实测账本）

抖音官方开源的 `douyin-open-cli 1.0.6` 非常香——能免费拉视频文稿、跑 V3 搜索、原生安全投稿、还能管 1.0.6 新出的自建卡片 AI 分身。但真拿它做**日常运营、对标拆解和起号选品**，你会立刻撞上 4 堵墙：

| 运营高频痛点 | 仅用官方 `douyin-open-cli 1.0.6` | 用 `douyin-pro-skill` 双引擎 | 实测成本 |
| --- | --- | --- | --- |
| **约 20% 爆款没有文稿**（报错 `28001007`） | 直接拿不到正文，拆解中断 | 优先免费 CLI；默认极速出指标不乱下原片（省 `$0.015`），加 `--download --transcribe` 或 `--auto-fallback-download` 按需无水印原片 + 本地 Whisper 兜底 | 默认 `$0.009` / 兜底另计 `$0.015` |
| **看不到真实播放量与互动率** | 公开作品不返回 `watch_cnt` 与 `interact_rate`，只能盲猜点赞 | 自动补齐星图真实播放量、互动率、赞播比、藏赞比、转赞比 | `$0.006` / 条 |
| **拆对标看不到全量作品与粉丝在搜什么** | `video list` 只能查自己；看不到对标完整主页、粉丝热搜词和画像 | **免扫码**拉任意对标完整主页作品算中位数/爆款率 + **粉丝近 3 天热搜词** + 8 维粉丝画像 + 相似对标 | `$0.018` / 账号（6 项全套） |
| **起号找不到小号爆款模板** | 只能关键词搜索，没有商业榜单 | 一键拉 **低粉爆款榜**（自动算爆粉比）、高完播率榜、高涨粉率榜、抖音实时热点指数 | `$0.003` / 榜 |
| **投稿容易超时、评论容易误发/重复回** | 120s 上传超时报错、`--yes` 容易误触发 | 投稿前 `ffprobe` 校验 + 估算上传秒数生成 `publish.json` 停在发前一步；评论自动防重检查，**底层硬拦截 `--yes`** | `$0.000`（100% 免费） |
| **1.0.6 官方托管 & 自建卡片 AI 分身** | 子命令多、协议与切流步骤容易踩坑 | 一键只读体检 + 官方托管 / `high-code-avatar`（服务卡/商品卡/小程序卡）安全路线图 | `$0.000`（100% 免费） |

---

## 快速安装与上手

### 零基础小白一句话安装（直接复制发给你的 AI Agent）

如果你用 **Claude Code / Codex / Antigravity / WorkBuddy**，不用手敲任何命令，直接把下面这句话发给它：

> 帮我安装并配置 `douyin-pro-skill`：先检查本机有没有装 `douyin-open-cli` 1.0.6+（没有就按官方指南 `https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli/douyin-open-cli-installation-guide.md` 帮我装好），再把 `https://github.com/erickkkyt/douyin-pro-skill` 装进我的 Agent Skills 目录，然后运行它的 `scripts/doctor.py` 做体检；如果需要扫码登录抖音，直接用 `douyin-open-cli auth login --begin` 把二维码图片发给我扫，等我回复“已确认”后再完成登录。

### 开发者手动一句话安装

```sh
git clone https://github.com/erickkkyt/douyin-pro-skill.git ~/.agents/skills/douyin-pro-skill
```

或使用 `npx skills` 安装：

```sh
npx skills add erickkkyt/douyin-pro-skill
```

无需 `pip install`——`scripts/` 下所有脚本 **100% 仅使用 Python 3.9+ 标准库**。

---

### 3 种开箱模式（丰俭由人，零成本起步）

| 开箱模式 | 需要配置什么 | 能用什么能力 | 费用说明 |
| --- | --- | --- | --- |
| **1. 零门槛免费纯 CLI 模式** | 仅安装并扫码登录 `douyin-open-cli 1.0.6`（不配 Key） | 免费文稿与画面描述、V3 搜索、个人作品复盘、安全投稿预检、评论防重草稿、官方与自建卡片 AI 分身 | **$0.000 永久免费**，绝不报错崩溃 |
| **2. 免扫码纯 BeatAPI 模式** | 仅配置 `BEATAPI_API_KEY`（无需扫码登录抖音） | 单条爆款真实播放量与互动率、免扫码对标全量深拆、粉丝近 3 天热搜词与 8 维画像、低粉爆款榜/高完播榜/实时指数、高清无水印原片下载 | 按次透明计费（单次 `$0.003` 起），每次运行末尾精确回显 `price_usd` |
| **3. 双引擎满血模式（推荐）** | 官方 CLI 已登录 + 配置 `BEATAPI_API_KEY` | 能免费走 CLI 的优先 0 元走 CLI；缺文稿（`28001007`）、真实播放量、全量对标、榜单与无水印下载自动无缝补齐 | **最省钱**：免费基底 + 商业能力按需逐笔透明计费 |

---

### 获取并一键永久绑定 `BEATAPI_API_KEY`（两步解锁商业数据）

1. **获取 Key**：前往 [https://beatapi.io](https://beatapi.io) 注册账号并在控制台创建一个 API Key（单次查询仅约 2–4 分钱，且脚本内置默认 `$0.20` 单次预算安全熔断，可通过 `--max-usd` 调节）；
2. **一键安全永久绑定**（先 0 成本调用 `GET /v1/usage` 校验，通过后自动持久化：macOS 存 Keychain、Linux/Windows 存 `0600` 权限文件 `~/.config/douyin-pro-skill/beatapi_key`，换新终端/新聊天窗口永久生效，绝不落入命令历史）：

```sh
# 推荐：交互式隐藏输入并 0 成本验活绑定
python3 ~/.agents/skills/douyin-pro-skill/scripts/doctor.py --bind-key

# 或通过 stdin 管道绑定（适合自动化 / AI 助手引导）
printf '%s' "$YOUR_KEY" | python3 ~/.agents/skills/douyin-pro-skill/scripts/doctor.py --bind-key-stdin
```

如只想当前终端临时生效，也可以设置环境变量：

```sh
# macOS / Linux (zsh / bash)
export BEATAPI_API_KEY="your_beatapi_key_here"
```

```powershell
# Windows PowerShell
$env:BEATAPI_API_KEY="your_beatapi_key_here"
```

3. **0 成本在线校验与体检**：

```sh
python3 ~/.agents/skills/douyin-pro-skill/scripts/doctor.py --check-key
python3 ~/.agents/skills/douyin-pro-skill/scripts/doctor.py
```

> **内置 0 成本本地短链 302 解析**：直接粘贴抖音 App 复制的 `https://v.douyin.com/...` 分享口令，脚本会自动先在本地跟踪 302 重定向提取 `item_id` / `sec_uid`，纯免费用户也能直解短链，付费用户也能省去额外解析费用。

---

## 6 大核心工作流演示

### 1. 单条爆款深度拆解（`breakdown.py`）
优先走免费 CLI 拉文稿与评论；默认运行**绝不自动下载原片**（省去 `$0.015`，仅花 `$0.009` 极速补齐真实播放量与互动率）。需要无水印原片和离线转写时，显式加 `--download --transcribe`（或加 `--auto-fallback-download` 仅在 CLI 返回 `28001007` 缺文稿时自动兜底）：
```sh
python3 scripts/breakdown.py --input "复制的抖音分享口令或链接" --comments
python3 scripts/breakdown.py --item-id 7713181938139470009
python3 scripts/breakdown.py --item-id 7713181938139470009 --download --transcribe
```

### 2. 对标账号商业级深拆（`competitor.py`）
免扫码拉任意对标完整主页作品（优先热榜账号库，中小/垂类号自动兜底全量用户搜索 `douyin.search.fetch_user_search`），自动算出**点赞中位数、爆款率、藏赞比/转赞比、高频话题、Top 5 爆款**，加上 `--with-fans` 直接拿**粉丝近 3 天热搜词（选题金矿）、粉丝画像、兴趣话题与相似对标**：
```sh
python3 scripts/competitor.py --query "影视飓风" --count 10 --with-fans
python3 scripts/competitor.py --query "花叔" --count 5
python3 scripts/competitor.py --query "影视飓风" --count 20 --with-fans --portrait-options 2,3,6
```

### 3. 真热点与起号雷达（`radar.py`）
每天早会 3 秒扫出「粉丝少但播放爆」的小号起号模板与实时热点指数；`--mode keyword` 支持免费 V3 关键词文稿聚类，未登录 CLI 时自动通过全站视频搜索（`fetch_video_search_v1/v2`）高命中拉回垂直行业视频：
```sh
python3 scripts/radar.py --mode low-fan --limit 10 --date-window 24
python3 scripts/radar.py --mode high-play --limit 10
python3 scripts/radar.py --mode hot-topic --limit 15
python3 scripts/radar.py --mode keyword --keyword "AI编程" --limit 10
```

### 4. 高清无水印原片与元数据下载（`download.py`）
单条或批量下载高清无水印视频，自动跑 `ffprobe` 校验编码/分辨率/时长，并生成 `.meta.json`：
```sh
python3 scripts/download.py --input "https://v.douyin.com/..." --output-dir ./output/downloads
python3 scripts/download.py --item-ids "7713181938139470009,7714324533066674752"
```

### 5. 个人复盘 + 安全投稿预检 + 评论防重回（`creator_ops.py`）
- **投稿防坑**：自动测算文件大小与上行带宽，提前预警官方 CLI 120s 上传超时并给 `ffmpeg` 压缩命令；生成 `publish.json`（默认 `private_status=1` 仅自己可见），**永远停在发前一步**。
- **评论防重**：检查本地账本与线上回复列表，防重复回复同一用户，**硬禁止自动发送、严禁批量刷评与私信骚扰**。
```sh
python3 scripts/creator_ops.py review --count 20
python3 scripts/creator_ops.py preflight-publish --file ./video.mp4 --title "你的标题 #话题" --upload-mbps 10 --out ./publish.json
python3 scripts/creator_ops.py comment-guard --video-id 7713181938139470009 --comment-id 123456 --draft "感谢关注！"
```

### 6. 官方 1.0.6 AI 分身与自建卡片分身向导（`avatar_guide.py`）
一键只读体检当前分身与场景运行方式（官方托管 vs 自己写代码定制），并提供 1.0.6 `high-code-avatar`（服务卡/小程序卡/商品卡）完整安全实施路线：
```sh
python3 scripts/avatar_guide.py status
python3 scripts/avatar_guide.py plan --mode custom-card
```

---

## 真实实测输出节选（3 条命令合计仅花 `$0.030`）

完整脱敏实测报告见 [examples/smoke-test-report.md](examples/smoke-test-report.md)：

- **低粉爆款榜（`$0.003`）**：实时捞出粉丝仅 `1,167` 却跑出 `956.7万` 播放的 **8197.6x 爆粉比**案例，以及粉丝 `1.6万`、播放 `1172.7万` 的通勤共鸣爆款。
- **单条爆款深拆（`$0.009`）**：对该条 9.2 秒通勤视频深拆，拿到真实播放量 **3134.5万**、互动率 **13.20%**、转发 `282.2万` / 点赞 `127.3万`（**转赞比 221.68%**）。
- **对标账号深拆 · 影视飓风（`$0.018`）**：免扫码算出样本点赞中位数 **37.5万**、爆款率 **40.00%**、藏赞比 `8.50%`、转赞比 `13.06%`，同时拿到粉丝近 3 天热搜词（`影石acepro3`、`影石acepro3价格` 等）、性别画像（`男性 69.0% / 女性 31.0%`）以及 8 个相似对标（野兽先生MrBeast、小Lin说、星球研究所等）。

---

## 安全红线与工程设计

- **零凭据硬编码 & 安全持久化**：按 `BEATAPI_API_KEY` 环境变量 → `~/.config/douyin-pro-skill/beatapi_key`（`0600`）→ macOS Keychain 顺序读取，不落盘、不打印任何明文 Key、Cookie 或个人私密数据。
- **单次运行预算熔断**：默认 `$0.20` 单次上限（`DOUYIN_PRO_MAX_USD` 或 `--max-usd` 可调，`0`=不限）；触达上限时自动熔断并保留已拉取的全部数据，绝不静默超支。
- **写操作底层熔断**：`scripts/engine.py` 中的 `DouyinCLIClient.run_readonly()` 对任何写命令或含 `--yes` 的调用直接抛出 `WriteGuardError`，强制交由人类确认后再手动执行。
- **零外部依赖**：纯 Python 3.9+ 标准库，随时运行 `python3 -m unittest discover -s tests -v` 验证全套路由与安全门禁。

---

## English Quick Overview

`douyin-pro-skill` is an open-source, zero-dependency Agent Skill that pairs ByteDance's free official `douyin-open-cli` (v1.0.6+) with on-demand commercial Douyin intelligence (317 endpoints via BeatAPI Social Data at `POST https://api.beatapi.io/v1/social-data/call`).

- **Free Mode (No API Key)**: Works out of the box with `douyin-open-cli 1.0.6` for transcripts, V3 search, safe upload/publish preflight, single-comment anti-duplicate guards, and official/high-code AI avatar guidance (`$0.000`).
- **BeatAPI-Only Mode (No QR Login)**: Set `BEATAPI_API_KEY` from [beatapi.io](https://beatapi.io) to analyze viral videos, full competitor homepages, 3-day fan trending keywords, 8-dimension fan portraits, low-follower viral billboards, and watermark-free HD downloads without scanning a Douyin QR code.
- **Full Dual-Engine Mode**: Uses the free official CLI first and upgrades seamlessly via BeatAPI only when needed, printing exact `price_usd` usage on every commercial run.
- **Safety First**: Zero hardcoded secrets, zero automated writes (`--yes` is strictly blocked at the engine layer), and zero bulk-spam features.

## License

[MIT](LICENSE)
