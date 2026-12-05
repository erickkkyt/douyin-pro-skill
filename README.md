# Douyin Pro Skill — 抖音官方 CLI v1.0.12 降级后的完整替代与操盘手工具箱

> **BeatAPI 317 个抖音商业数据接口全量接管 + 官方 `douyin-open-cli v1.0.12` 个人只读底座**
> 零外部 Python 依赖 · 免扫码即跑 · 费用逐笔透明 · 内置 `$0.20` 预算安全熔断
>
> **Dual-Engine Douyin Operator Toolkit for AI Agents** (Claude Code / Codex / Antigravity / WorkBuddy). Built to seamlessly replace the read & search capabilities removed in official `douyin-open-cli` v1.0.10–1.0.12 with 317 commercial Douyin endpoints via [BeatAPI](https://beatapi.io), while retaining zero-cost personal reads (`video list`, `user favorites`). Zero third-party Python dependencies.

---

## 官方 CLI `v1.0.12` 砍掉了什么？`douyin-pro-skill` 怎么全面接管？

抖音官方 `douyin-open-cli` 在 `v1.0.10–1.0.12` 中强制自动升级并连续收窄能力：移除了站内 V3 搜索（服务端直接报 `28001056`）、公开作品详情（`video get`）、公开评论读写（`comment`）、AI 分身（`avatar` / `high-code-avatar`）和自动投稿（`video upload/publish`），同时在服务端把 `video text` 锁死为 **「只能查自己的视频」**（`28001007`）。

下表为实测后的能力接管与边界真相：

| 运营核心能力 | 官方 `douyin-open-cli v1.0.12` | `douyin-pro-skill`（BeatAPI 317 接口 + 本地工具链） | 实测成本 |
| --- | --- | --- | --- |
| **站内搜索（搜视频 / 搜图文 / 搜用户 / 下拉推荐词）** | ❌ 整组 `search` 删除，旧版报 `28001056` 已下线 | ✅ **全面接管且更强**：全站视频搜索 `v1/v2` + 全站图文搜索 `v3` + 全量用户搜索 + 抖音下拉长尾推荐词 | `$0.003`–`$0.030` |
| **公开作品详情 & 真实播放量/互动率** | ❌ `video get` 已删除；官方从来不给播放量 | ✅ **免扫码接管**：`fetch_one_video` 完整详情 + 星图 `get_item_play_count` 真实播放量、互动率、赞播/藏赞/转赞比 | `$0.009` / 条 |
| **他人公开爆款口播逐字稿** | ❌ `video text` 服务端锁死「只能查自己的视频」（连自己收藏的别人视频都拒查） | ✅ **无水印原片直下 + 本地 Whisper 离线出稿**：任意公开爆款可一键导出 `.txt` 与 `.srt` 字幕 | `$0.015` / 条（加 `--download --transcribe`） |
| **读公开评论、楼中楼与评论词云** | ❌ 整个 `comment` 分组在 v1.0.12 全删 | ✅ **全面接管**：`fetch_video_comments` 一级高赞评论 + `fetch_video_comment_replies` 楼中楼 + 评论区热词词云权重 | `$0.003` / 次 |
| **对标账号全量主页 + 粉丝热搜词与画像** | ❌ 只能查自己作品，无法跨账号 | ✅ **免扫码深拆**：任意对标主页作品算点赞中位数/爆款率 + **粉丝近 3 天热搜词** + 8 维粉丝画像 + 相似对标 | `$0.018` / 账号（全套） |
| **起号雷达商业榜单** | ❌ 无榜单能力 | ✅ **低粉爆款榜**（自动算爆粉比）、高完播率榜、高涨粉率榜、抖音实时热点指数榜 | `$0.003` / 榜 |
| **个人作品复盘 & 个人收藏夹导入** | ✅ 仅剩的个人只读能力（`video list` / `user favorites`） | ✅ **0 元复用并升级**：已适配 v1.0.12 新结构，支持一键导出抖音收藏夹爆款清单，并可选联动 BeatAPI 批量补真实播放量 | `$0.000`（补播放量按批另计） |
| **写操作（自动投稿 / 本人代回评论 / AI 分身）** | ❌ 已在 v1.0.10–1.0.12 全面移除 | ⚪ **明确边界，不触碰账号风控写操作**：保留 100% 离线 `ffprobe` 发布前成片质检；发布与回复请走抖音创作者平台 `creator.douyin.com` | `$0.000`（纯本地） |

---

## 快速安装与上手

### 零基础小白一句话安装（直接复制发给你的 AI Agent）

如果你用 **Claude Code / Codex / Antigravity / WorkBuddy**，直接把下面这句话发给它：

> 帮我安装并配置 `douyin-pro-skill`：把 `https://github.com/erickkkyt/douyin-pro-skill` 装进我的 Agent Skills 目录，运行它的 `scripts/doctor.py` 做体检；如果还没绑定 BeatAPI Key，引导我去 `https://beatapi.io` 创建 Key 并用 `doctor.py --bind-key` 安全绑定；如果我需要导出自己的抖音收藏夹或复盘自己作品，再帮我检查并配置官方 `douyin-open-cli`。

### 开发者手动安装

```sh
git clone https://github.com/erickkkyt/douyin-pro-skill.git ~/.agents/skills/douyin-pro-skill
```

或使用 `npx skills` 安装：

```sh
npx skills add erickkkyt/douyin-pro-skill
```

无需 `pip install`——`scripts/` 下所有脚本 **100% 仅使用 Python 3.9+ 标准库**。

---

### 获取并一键永久绑定 `BEATAPI_API_KEY`（免扫码直接满血）

1. **获取 Key**：前往 [https://beatapi.io](https://beatapi.io) 注册账号并在控制台创建 API Key（单次查询仅约 2–4 分钱，脚本默认自带 `$0.20` 单次预算安全熔断，可用 `--max-usd` 调节）；
2. **一键安全永久绑定**（先 0 成本调用 `GET /v1/usage` 校验，通过后自动持久化：macOS 存 Keychain、Linux/Windows 存 `0600` 权限文件 `~/.config/douyin-pro-skill/beatapi_key`，换新终端/新聊天窗口永久生效，绝不落入命令历史）：

```sh
# 推荐：交互式隐藏输入并 0 成本验活绑定
python3 ~/.agents/skills/douyin-pro-skill/scripts/doctor.py --bind-key

# 或通过 stdin 管道绑定（适合自动化 / AI 助手引导）
printf '%s' "$YOUR_KEY" | python3 ~/.agents/skills/douyin-pro-skill/scripts/doctor.py --bind-key-stdin
```

3. **0 成本在线校验与体检**：

```sh
python3 ~/.agents/skills/douyin-pro-skill/scripts/doctor.py --check-key
python3 ~/.agents/skills/douyin-pro-skill/scripts/doctor.py
```

> **内置 0 成本本地短链 302 解析**：直接粘贴抖音 App 复制的 `https://v.douyin.com/...` 分享口令，脚本会自动先在本地跟踪 302 重定向提取 `item_id` / `sec_uid`，省去额外短链解析费用。

---

## 5 大核心工作流演示

### 1. 单条爆款深度拆解（`breakdown.py`）
免扫码拉取任意公开作品完整详情、星图真实播放量与互动率、高赞一级评论、指定评论楼中楼与评论热词词云；默认不下载原片（省 `$0.015`，单条仅 `$0.009`）；需要提取他人爆款完整口播逐字稿时加 `--download --transcribe`：
```sh
python3 scripts/breakdown.py --input "复制的抖音分享口令或链接" --comments --comment-words
python3 scripts/breakdown.py --item-id 7713181938139470009 --comments --reply-comment-id <一级评论ID>
python3 scripts/breakdown.py --item-id 7713181938139470009 --download --transcribe
```

### 2. 对标账号商业级深拆（`competitor.py`）
免扫码拉任意对标完整主页作品（热榜账号库优先，中小/垂类号自动兜底全量用户搜索 `douyin.search.fetch_user_search`），自动算出**点赞中位数、爆款率、藏赞比/转赞比、高频话题、Top 5 爆款**，加上 `--with-fans` 拿**粉丝近 3 天热搜词（选题金矿）、8 维粉丝画像、兴趣话题与相似对标**：
```sh
python3 scripts/competitor.py --query "影视飓风" --count 10 --with-fans
python3 scripts/competitor.py --query "花叔" --count 5
python3 scripts/competitor.py --query "影视飓风" --count 20 --with-fans --portrait-options 2,3,6
```

### 3. 起号榜单与全站搜索雷达（`radar.py`）
完整补齐官方 CLI 下线的站内搜视频与搜图文，并叠加商业起号榜单与下拉长尾推荐词：
```sh
python3 scripts/radar.py --mode low-fan --limit 10 --date-window 24
python3 scripts/radar.py --mode high-play --limit 10
python3 scripts/radar.py --mode hot-topic --limit 15
python3 scripts/radar.py --mode keyword --keyword "AI编程" --limit 10
python3 scripts/radar.py --mode image-text --keyword "副业" --limit 10
python3 scripts/radar.py --mode suggest --keyword "出海增长" --limit 10
```

### 4. 高清无水印原片与元数据下载（`download.py`）
单条或批量下载高清无水印视频，自动跑 `ffprobe` 校验编码/分辨率/时长，并生成 `.meta.json`（加 `--transcribe` 自动本地 Whisper 出 `.txt`/`.srt`）：
```sh
python3 scripts/download.py --input "https://v.douyin.com/..." --output-dir ./output/downloads
python3 scripts/download.py --item-ids "7713181938139470009,7714324533066674752" --transcribe
```

### 5. 个人抖音收藏夹导入 + 个人作品复盘 + 本地成片质检（`creator_ops.py`）
把官方 CLI `v1.0.12` 仅剩的免费个人只读能力榨干到极致：平时手机刷到爆款点收藏 → 回来一句命令批量导出清单并按真实播放量排序，直接送进 `breakdown.py` 深拆！
```sh
# 1. 免费导出自己抖音收藏夹里的爆款清单（可选 --with-play-stats 批量补真实播放量）
python3 scripts/creator_ops.py favorites --count 20 --with-play-stats

# 2. 复盘自己最近发布的作品（适配 v1.0.12 AwemeList 新结构）
python3 scripts/creator_ops.py review --count 20 --with-play-stats

# 3. 纯本地成片发布前质检（ffprobe 编码/分辨率/时长/体积/标题字数检查，质检通过后去 creator.douyin.com 发布）
python3 scripts/creator_ops.py preflight-publish --file ./video.mp4 --title "你的标题 #话题"
```

---

## 真实实测输出节选（3 条命令合计仅花 `$0.030`）

完整脱敏实测报告见 [examples/smoke-test-report.md](examples/smoke-test-report.md)：

- **低粉爆款榜（`$0.003`）**：实时捞出粉丝仅 `1,167` 却跑出 `956.7万` 播放的 **8197.6x 爆粉比**案例，以及粉丝 `1.6万`、播放 `1172.7万` 的通勤共鸣爆款。
- **单条爆款深拆（`$0.009`）**：对该条 9.2 秒通勤视频深拆，拿到真实播放量 **3134.5万**、互动率 **13.20%**、转发 `282.2万` / 点赞 `127.3万`（**转赞比 221.68%**）。
- **对标账号深拆 · 影视飓风（`$0.018`）**：免扫码算出样本点赞中位数 **37.5万**、爆款率 **40.00%**、藏赞比 `8.50%`、转赞比 `13.06%`，同时拿到粉丝近 3 天热搜词（`影石acepro3`、`影石acepro3价格` 等）、性别画像（`男性 69.0% / 女性 31.0%`）以及 8 个相似对标。

---

## 安全红线与工程设计

- **零凭据硬编码 & 安全持久化**：按 `BEATAPI_API_KEY` 环境变量 → `~/.config/douyin-pro-skill/beatapi_key`（`0600`）→ macOS Keychain 顺序只读读取，绝不打印、落盘明文 Key 或污染命令历史。
- **单次运行预算熔断**：默认 `$0.20` 单次上限（`DOUYIN_PRO_MAX_USD` 或 `--max-usd` 可调，`0`=不限）；触达上限自动熔断并保留已拉取的全部数据。
- **只读白名单硬拦截**：`scripts/engine.py` 中的 `DouyinCLIClient.run_readonly()` 仅放行 `v1.0.12` 确认存在的 5 条只读 CLI 命令，对任何非只读命令或 `--yes` 直接抛出 `WriteGuardError`。
- **零外部依赖**：纯 Python 3.9+ 标准库，随时运行 `python3 -m unittest discover -s tests -v` 验证全套路由与安全门禁。

---

## English Quick Overview

After ByteDance's official `douyin-open-cli` v1.0.10–1.0.12 removed site-wide search (`search`), public video details (`video get`), comments (`comment`), AI avatars (`avatar`), publishing (`video upload/publish`), and locked `video text` to own videos only, `douyin-pro-skill` delivers a zero-dependency full replacement for all read, search, and research workflows via **317 commercial Douyin endpoints on [BeatAPI](https://beatapi.io)** — while still reusing the free official CLI for personal published videos (`video list`) and personal favorites importing (`user favorites`).

- **BeatAPI-Only Mode (No QR Login Required)**: Full-site video/image-text/user search, search suggestions, single viral video breakdown with real Xingtu play counts & engagement rates, top comments & nested replies & comment word clouds, full competitor homepages with 3-day fan search keywords & 8-dimension fan portraits, low-follower viral billboards, and watermark-free HD downloads + local Whisper transcription.
- **Dual-Engine Mode**: Adds zero-cost personal published-video review and personal Douyin favorites queue importing on top of BeatAPI.
- **Strict Read-Only & Cost Transparency**: Every commercial call reports exact `price_usd` with a default `$0.20` per-run budget circuit breaker; zero automated account mutations.

## License

[MIT](LICENSE)
