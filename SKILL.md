---
name: douyin-pro-skill
description: 双引擎抖音操盘手工具箱（官方免费 douyin-open-cli 1.0.6 + BeatAPI 317 个抖音商业数据接口按需增强）。用于单条爆款拆解（含20%缺文稿无水印下载+真实播放量补全）、对标账号免扫码全量深拆（点赞中位数/爆款率/粉丝近3天热搜词/粉丝画像/相似对标）、低粉爆款榜与热点起号雷达、无水印高清原片下载、个人复盘与安全投稿预检（防120s超时）、评论防重回检查、以及1.0.6官方托管/自建卡片AI分身助手。零外部Python依赖，未配BEATAPI_API_KEY时优雅降级为100%免费官方CLI模式。
---

# Douyin Pro Skill（双引擎抖音操盘手工具箱）

把**官方免费 `douyin-open-cli 1.0.6`**（文稿/画面描述、V3 搜索、自己作品、原生投稿、评论、AI 分身与自建卡片分身）与 **BeatAPI Social Data 317 个抖音商业接口**（真实播放量与互动率、免扫码对标全量作品、粉丝近 3 天热搜词、8 维粉丝画像、低粉爆款榜、无水印原片直下）合成一套零依赖、费用透明、防误发的 Agent 工作流。

## 快速体检（首次使用必跑）

```sh
python3 scripts/doctor.py
```

- **零门槛免费模式（不配 `BEATAPI_API_KEY`）**：100% 免费跑通 `douyin-open-cli 1.0.6`，不会报错崩溃；商业指标自动跳过并提示解锁方式。
- **双引擎满血模式（配置 `BEATAPI_API_KEY`）**：优先免费用官方 CLI，缺口能力按需调用 BeatAPI，并在每次输出末尾精确回显本次消耗的 `price_usd` 与调用的 `action` 清单。

## 双引擎路由总表

| 用户诉求 | 调用脚本 | 免费模式（仅 CLI） | 满血模式（CLI + BeatAPI） |
| --- | --- | --- | --- |
| **拆单条爆款**（口令/短链/ID） | `scripts/breakdown.py` | `video get` + `video text` + `comment list` | 自动补真实播放量/互动率；缺文稿 (`28001007`) 自动无水印原片 + 可选本地 Whisper 兜底 |
| **深拆对标账号**（昵称/主页/sec_uid） | `scripts/competitor.py` | V3 搜索关键词样本 | **免扫码**拉全量作品算中位数/爆款率 + 粉丝近 3 天热搜词 + 粉丝画像 + 兴趣话题 + 相似对标 |
| **扫热点 / 找起号爆款** | `scripts/radar.py` | `--mode keyword` 跑 V3 搜索文稿聚类 | 低粉爆款榜 / 高完播率榜 / 高涨粉率榜 / 抖音实时热点指数榜 |
| **下无水印高清原片** | `scripts/download.py` | 提示 CLI 不支持下载并安全退出 | 高清无水印原片直下 + 自动 `ffprobe` 校验 + `.meta.json` |
| **个人复盘 / 安全投稿 / 评论防重** | `scripts/creator_ops.py` | 复盘、120s 上传超时预检、`publish.json`、评论防重草稿 | 复盘额外支持 `--with-play-stats` 补全真实播放量 |
| **AI 分身 / 1.0.6 自建卡片分身** | `scripts/avatar_guide.py` | 全量免费支持：只读体检 + 官方托管 / `high-code-avatar` 实施清单 | 同左（100% 免费） |

## 6 大高频命令速查

```sh
# 1. 单条爆款深度拆解（不下载原片 / 强制下载并本地转写）
python3 scripts/breakdown.py --input "<抖音分享链接或口令>" --comments
python3 scripts/breakdown.py --item-id <作品ID> --no-download
python3 scripts/breakdown.py --item-id <作品ID> --download --transcribe

# 2. 对标账号商业级深拆（全量作品 + 粉丝热搜词 + 画像 + 相似账号）
python3 scripts/competitor.py --query "影视飓风" --count 20 --with-fans
python3 scripts/competitor.py --query "影视飓风" --count 20 --with-fans --portrait-options 2,3,6

# 3. 起号与热点雷达（低粉爆款榜 / 高完播 / 高涨粉 / 实时指数 / 关键词）
python3 scripts/radar.py --mode low-fan --limit 10 --date-window 24
python3 scripts/radar.py --mode hot-topic --limit 15
python3 scripts/radar.py --mode keyword --keyword "AI工具" --limit 10

# 4. 高清无水印原片与元数据下载
python3 scripts/download.py --input "<抖音分享链接或ID>" --output-dir ./output/downloads

# 5. 个人复盘 + 安全投稿预检 + 单条评论防重草稿（停在写入前一步）
python3 scripts/creator_ops.py review --count 20
python3 scripts/creator_ops.py preflight-publish --file ./demo.mp4 --title "最终标题 #话题" --out ./publish.json
python3 scripts/creator_ops.py comment-guard --video-id <作品ID> --comment-id <评论ID> --draft "回复草稿"

# 6. 官方 1.0.6 AI 分身状态体检与搭建路线
python3 scripts/avatar_guide.py status
python3 scripts/avatar_guide.py plan --mode custom-card
```

> 所有脚本均支持 `--json`（供 Agent 精确二次分析）和 `--no-beatapi`（强制纯免费模式运行）。

## 按需查阅参考文档

- 能力对比、317 个抖音接口透明参考费率与降级决策树：见 [references/cli-vs-api.md](references/cli-vs-api.md)
- 6 大工作流的 Agent 分析框架与交付模板：见 [references/workflows.md](references/workflows.md)
- 实测接口行为、字段坑点与兜底策略：见 [references/experience.md](references/experience.md)

## 不可逾越的安全与透明红线

1. **写操作零误发**：所有抖音写操作（`video upload` / `video publish` / `comment create` / `comment reply` / `avatar` 变更）在脚本层硬性拦截 `--yes`，永远停在预检、草稿或 `publish.json`，必须由用户亲自确认后手动执行。
2. **禁止灰产滥用**：绝不做批量刷评、绝不做私信骚扰、绝不试探未开放的群聊场景。
3. **费用完全透明**：凡调用 BeatAPI，必在输出 JSON 和可读报告中如实展示本次总费用（`price_usd`）及逐条调用记录。
4. **凭据零泄露**：BeatAPI Key 仅从 `BEATAPI_API_KEY` 环境变量或 macOS Keychain（`service=beatapi-api-key, account=beatapi-social-media`）只读获取，严禁打印、落盘或写入对话。
