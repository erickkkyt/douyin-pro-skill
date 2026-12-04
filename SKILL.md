---
name: douyin-pro-skill
description: 双引擎抖音操盘手工具箱（官方免费 douyin-open-cli 1.0.6 + BeatAPI 317 个抖音商业数据接口按需增强）。用于单条爆款拆解（含20%缺文稿无水印下载+真实播放量补全）、对标账号免扫码全量深拆（点赞中位数/爆款率/粉丝近3天热搜词/粉丝画像/相似对标）、低粉爆款榜与热点起号雷达、无水印高清原片下载、个人复盘与安全投稿预检（防120s超时）、评论防重回检查、以及1.0.6官方托管/自建卡片AI分身助手。零外部Python依赖，未配BEATAPI_API_KEY时优雅降级为100%免费官方CLI模式。
---

# Douyin Pro Skill（双引擎抖音操盘手工具箱）

把**官方免费 `douyin-open-cli 1.0.6`**（文稿/画面描述、V3 搜索、自己作品、原生投稿、评论、AI 分身与自建卡片分身）与 **BeatAPI Social Data 317 个抖音商业接口**（真实播放量与互动率、免扫码对标全量作品、粉丝近 3 天热搜词、8 维粉丝画像、低粉爆款榜、无水印原片直下）合成一套零依赖、费用透明、防误发的 Agent 工作流。

> **路径执行铁律（跨目录必守）**：下文中 `$SKILL_DIR` 指**本 `SKILL.md` 文件所在的绝对目录**。无论用户当前处于哪个工作目录唤起本 Skill，Agent 都**必须使用绝对路径或 `"$SKILL_DIR/scripts/..."` 执行脚本**，严禁依赖当前工作目录的相对路径 `scripts/...`。

---

## 用户说人话 → 自动触发模式

| 用户自然口语 | 自动路由脚本 | 执行重点 |
| --- | --- | --- |
| “帮我拆一下这条抖音为什么爆 / 提一下文案” | `breakdown.py` | 优先免费 CLI 拿文稿，自动补真实播放量与互动率（默认不下原片省 `$0.015`）；需要无水印原片/离线转写时加 `--download --transcribe` 或 `--auto-fallback-download` |
| “帮我扒一下 XX 对标账号 / 看看他粉丝最近在搜啥” | `competitor.py` | 免扫码拉完整主页算点赞中位数/爆款率（中小号自动兜底全量用户搜索）+ 粉丝近 3 天热搜词 + 粉丝画像 + 相似对标 |
| “最近抖音什么好起号 / 低粉爆款榜看一眼 / 搜下 XX 热点” | `radar.py` | 低粉爆款榜（带爆粉比）/ 高完播 / 高涨粉 / 实时热点指数 / V3 关键词或全站视频搜索 |
| “帮我把这条抖音无水印原片下下来” | `download.py` | 高清无水印原片直下 + 自动 `ffprobe` 校验分辨率/时长/码率 + `.meta.json` |
| “复盘我最近作品 / 帮我发条视频 / 帮我回这条评论” | `creator_ops.py` | 个人复盘 / 120s 上传超时预检与 `publish.json` / 单条评论防重草稿（严禁自动发送） |
| “帮我开抖音 AI 分身 / 搞个能发商品卡的自建分身” | `avatar_guide.py` | 只读体检当前状态 + 官方托管或 1.0.6 `high-code-avatar` 自建卡片分身分步向导 |

---

## 首次体检、扫码登录与 BeatAPI Key 配置

### 1. 一键环境体检（首次必跑）

```sh
python3 "$SKILL_DIR/scripts/doctor.py"
```

- **零门槛免费模式（不配 `BEATAPI_API_KEY`）**：100% 免费跑通 `douyin-open-cli 1.0.6`，不会报错崩溃；商业指标自动跳过并提示解锁方式。
- **免扫码商业模式（仅配 `BEATAPI_API_KEY`）**：无需扫码登录抖音，即可直接拆单条爆款、深拆任意对标、扫低粉爆款榜和下载无水印原片。
- **双引擎满血模式（CLI 已登录 + `BEATAPI_API_KEY`）**：优先免费用官方 CLI，缺口能力按需调用 BeatAPI，并在每次输出末尾精确回显本次消耗的 `price_usd` 与调用清单。

### 2. 官方免费 CLI 安装与 Agent 非阻塞扫码流程

- 如体检提示未安装官方 CLI，按抖音官方安装指南安装 v1.0.6+：
  `https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli/douyin-open-cli-installation-guide.md`
- 如需免费使用 CLI 能力（文稿/V3 搜索/个人复盘/投稿/评论/AI 分身）且未登录，Agent 必须使用**非阻塞两步扫码**：
  1. 执行 `douyin-open-cli auth login --begin`，读取返回的 `data.qr_image_path` 与 `data.expires_at`；
  2. **把该 `qr_image_path` 二维码图片直接展示给用户扫码**（不要只打印路径让用户盲找），提示用户用抖音「扫一扫」确认授权后回复「已确认」；
  3. 收到用户确认后，再执行 `douyin-open-cli auth login --complete` 核验登录成功。

### 3. 可选：`BEATAPI_API_KEY` 获取与配置（解锁商业数据）

1. 前往 [https://beatapi.io](https://beatapi.io) 注册并创建 API Key；
2. 按当前系统设置环境变量（macOS 亦支持存入 Keychain `service=beatapi-api-key, account=beatapi-social-media`）：

```sh
# macOS / Linux (zsh / bash)
export BEATAPI_API_KEY="your_beatapi_key_here"
```

```powershell
# Windows PowerShell
$env:BEATAPI_API_KEY="your_beatapi_key_here"
```

---

## 6 大高频命令速查

```sh
# 1. 单条爆款深度拆解（默认不下原片仅约 $0.009；需要原片/离线转写显式加 --download --transcribe）
python3 "$SKILL_DIR/scripts/breakdown.py" --input "<抖音分享链接或口令>" --comments
python3 "$SKILL_DIR/scripts/breakdown.py" --item-id <作品ID>
python3 "$SKILL_DIR/scripts/breakdown.py" --item-id <作品ID> --download --transcribe
python3 "$SKILL_DIR/scripts/breakdown.py" --item-id <作品ID> --auto-fallback-download --transcribe

# 2. 对标账号商业级深拆（热榜 + 中小号全量用户搜索兜底 + 粉丝热搜词/画像/相似账号）
python3 "$SKILL_DIR/scripts/competitor.py" --query "影视飓风" --count 20 --with-fans
python3 "$SKILL_DIR/scripts/competitor.py" --query "花叔" --count 10
python3 "$SKILL_DIR/scripts/competitor.py" --query "影视飓风" --count 20 --with-fans --portrait-options 2,3,6

# 3. 起号与热点雷达（低粉爆款榜 / 高完播 / 高涨粉 / 实时指数 / 全站关键词搜索）
python3 "$SKILL_DIR/scripts/radar.py" --mode low-fan --limit 10 --date-window 24
python3 "$SKILL_DIR/scripts/radar.py" --mode hot-topic --limit 15
python3 "$SKILL_DIR/scripts/radar.py" --mode keyword --keyword "AI编程" --limit 10

# 4. 高清无水印原片与元数据下载
python3 "$SKILL_DIR/scripts/download.py" --input "<抖音分享链接或ID>" --output-dir ./output/downloads

# 5. 个人复盘 + 安全投稿预检 + 单条评论防重草稿（停在写入前一步）
python3 "$SKILL_DIR/scripts/creator_ops.py" review --count 20
python3 "$SKILL_DIR/scripts/creator_ops.py" preflight-publish --file ./demo.mp4 --title "最终标题 #话题" --out ./publish.json
python3 "$SKILL_DIR/scripts/creator_ops.py" comment-guard --video-id <作品ID> --comment-id <评论ID> --draft "回复草稿"

# 6. 官方 1.0.6 AI 分身状态体检与搭建路线
python3 "$SKILL_DIR/scripts/avatar_guide.py" status
python3 "$SKILL_DIR/scripts/avatar_guide.py" plan --mode custom-card
```

> 所有脚本均支持 `--json`（供 Agent 精确二次分析）和 `--no-beatapi`（强制纯免费模式运行）。

## 双引擎路由总表与参考文档

- 能力对比、317 个抖音接口透明参考费率与降级决策树：见 [references/cli-vs-api.md](references/cli-vs-api.md)
- 6 大工作流的 Agent 分析框架与交付模板：见 [references/workflows.md](references/workflows.md)
- 实测接口行为、字段坑点与兜底策略：见 [references/experience.md](references/experience.md)

## 不可逾越的安全与透明红线

1. **写操作零误发**：所有抖音写操作（`video upload` / `video publish` / `comment create` / `comment reply` / `avatar` 变更）在脚本层硬性拦截 `--yes`，永远停在预检、草稿或 `publish.json`，必须由用户亲自确认后手动执行。
2. **禁止灰产滥用**：绝不做批量刷评、绝不做私信骚扰、绝不试探未开放的群聊场景。
3. **费用完全透明**：凡调用 BeatAPI，必在输出 JSON 和可读报告中如实展示本次总费用（`price_usd`）及逐条调用记录。
4. **凭据零泄露**：BeatAPI Key 仅从 `BEATAPI_API_KEY` 环境变量或 macOS Keychain（`service=beatapi-api-key, account=beatapi-social-media`）只读获取，严禁打印、落盘或写入对话。
