---
name: douyin-pro-skill
description: 抖音操盘手双引擎工具箱（适配官方 douyin-open-cli v1.0.12 个人只读底座 + BeatAPI 317 个抖音商业数据接口全量补位）。当官方 CLI v1.0.12 下线站内搜索、他人作品详情/文稿与公开评论后，用 BeatAPI 完整接管全站搜视频/搜图文/搜用户/下拉推荐词、单条爆款深拆（真实播放量+互动率+高赞评论与楼中楼+评论词云+无水印原片直下与本地 Whisper 逐字稿）、免扫码对标主页全量深拆（点赞中位数/爆款率/粉丝近3天热搜词/8维画像/相似对标）、低粉爆款榜/高完播/实时热点雷达；同时继续 0 元复用官方 CLI 个人作品复盘与抖音收藏夹爆款导入，提供纯离线本地成片发布前质检。零外部 Python 依赖，费用逐笔透明，内置 $0.20 单次预算熔断。
---

# Douyin Pro Skill（抖音操盘手双引擎工具箱 · v1.0.12 适配版）

官方 `douyin-open-cli` 在 `v1.0.10–1.0.12` 中移除了站内搜索、公开作品详情、公开评论、AI 分身与自动投稿，且服务端限制 `video text` 仅可查询自己的视频，仅保留 `video list`（自己作品）、`user favorites`（自己收藏夹）与 `video text`（仅限自己视频）三个只读命令。

本工具箱采用**双引擎架构**：
- **引擎 A · BeatAPI Social Data（317 个抖音接口，免扫码全量接管）**：补齐官方移除的全部只读运营能力——全站搜视频/搜图文/搜用户/下拉长尾词、任意公开作品详情与星图真实播放量/互动率、一级评论与楼中楼回复、评论区热词词云、免扫码对标全量主页+粉丝近 3 天热搜词+8 维画像、低粉爆款榜/高完播榜/实时热点指数、以及高清无水印原片直下 + 本地 Whisper 离线出任意爆款逐字稿；
- **引擎 B · 官方免费 `douyin-open-cli v1.0.12+`（可选个人只读底座）**：0 元复盘自己最近发布的作品、0 元导出抖音收藏夹爆款清单并一键送入拆解队列。

> **路径执行铁律（跨目录必守）**：下文中 `$SKILL_DIR` 指**本 `SKILL.md` 文件所在的绝对目录**。无论用户当前处于哪个工作目录唤起本 Skill，Agent 都**必须使用绝对路径或 `"$SKILL_DIR/scripts/..."` 执行脚本**，严禁依赖当前工作目录的相对路径 `scripts/...`。

---

## 用户说人话 → 自动触发模式

| 用户自然口语 | 自动路由脚本 | 执行重点 |
| --- | --- | --- |
| “帮我拆一下这条抖音为什么爆 / 提一下文案 / 看评论区在讨论什么” | `breakdown.py` | 本地 302 零成本解短链 + BeatAPI 拿详情/星图真实播放量与互动率/高赞评论/楼中楼/评论词云（默认不下原片省 `$0.015`）；拆解他人爆款逐字稿加 `--download --transcribe` 走无水印原片 + 本地 Whisper |
| “帮我扒一下 XX 对标账号 / 看看他粉丝最近在搜啥” | `competitor.py` | 免扫码拉完整主页算点赞中位数/爆款率（热榜库 + 中小号全量用户搜索兜底）+ 粉丝近 3 天热搜词 + 8 维粉丝画像 + 相似对标 |
| “最近抖音什么好起号 / 低粉爆款榜 / 搜一下 XX 视频或图文 / 查下拉词” | `radar.py` | 低粉爆款榜（带爆粉比）/ 高完播 / 高涨粉 / 实时热点指数 / 全站视频搜索 (`keyword`) / 全站图文搜索 (`image-text`) / 搜索下拉推荐词 (`suggest`) |
| “帮我把这条抖音无水印原片下下来” | `download.py` | 高清无水印原片直下 + 自动 `ffprobe` 校验分辨率/时长/码率 + `.meta.json` |
| “把我抖音收藏夹里的爆款导出来 / 复盘我最近作品 / 检查成片能不能发” | `creator_ops.py` | `favorites` 免费导入收藏夹爆款清单 / `review` 个人作品复盘（均支持 `--with-play-stats` 补真实播放量）/ `preflight-publish` 100% 离线成片质检 |

---

## 首次体检、BeatAPI Key 绑定与可选扫码登录

### 1. 一键环境体检（首次必跑）

```sh
python3 "$SKILL_DIR/scripts/doctor.py"
```

- **免扫码全量模式（推荐，仅配 `BEATAPI_API_KEY`）**：无需安装或扫码登录官方 CLI，即可跑通全站搜视频/图文/用户、单条爆款深拆、高赞评论与楼中楼、免扫码对标全量深拆、低粉爆款榜和无水印原片直下。
- **双引擎满血模式（`BEATAPI_API_KEY` + 官方 CLI 已登录）**：在全量能力基础上，额外解锁 0 元个人作品复盘与 0 元个人抖音收藏夹导入。
- **纯个人只读免费模式（不配 Key，仅登录官方 CLI）**：免费使用个人作品列表、个人收藏夹导出与自己视频文稿查询，以及离线成片质检，不报错崩溃。

### 2. `BEATAPI_API_KEY` 一键永久绑定与 0 成本验活（AI 主动引导流程）

当用户触发全站搜索、爆款拆解、评论分析、对标深拆、商业榜单或无水印下载但本机未配置 Key 时，Agent 应主动按以下 3 步引导用户：
1. **给领 Key 入口**：直接发送 [https://beatapi.io](https://beatapi.io) 让用户注册/登录创建 API Key，并说明单次查询仅约 2–4 分钱（`$0.003`–`$0.009`）、**默认自带单次 `$0.20` 预算熔断保护**（可用 `--max-usd` 调整）；
2. **安全永久绑定（不落 shell 历史，以后换新终端/新聊天窗口永久生效）**：
   - 交互安全输入（推荐）：
     ```sh
     python3 "$SKILL_DIR/scripts/doctor.py" --bind-key
     ```
   - 或通过 stdin 管道绑定（先 0 成本调用 `GET /v1/usage` 校验，通过才永久写入 macOS Keychain 或 `0600` 权限文件 `~/.config/douyin-pro-skill/beatapi_key`）：
     ```sh
     printf '%s' "$YOUR_KEY" | python3 "$SKILL_DIR/scripts/doctor.py" --bind-key-stdin
     ```
   - 如只想当前终端临时生效，也支持环境变量 `BEATAPI_API_KEY`。
3. **随时 0 成本连通校验**：
   ```sh
   python3 "$SKILL_DIR/scripts/doctor.py" --check-key
   ```

> **本地 302 零成本短链解析**：凡用户贴来 `https://v.douyin.com/...` 分享口令，脚本均会先通过本地 HTTP 302 跳转 0 成本提取 `item_id` / `sec_uid`，省去额外短链解析 API 费用。

### 3. 可选：官方 CLI 安装与非阻塞扫码（用于个人收藏夹导入与自己作品复盘）

- 官方安装指南：`https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli/douyin-open-cli-installation-guide.md`
- Agent 必须使用**非阻塞两步扫码**：
  1. 执行 `douyin-open-cli auth login --begin`，读取 `data.qr_image_path` 与 `data.expires_at`；
  2. **把该 `qr_image_path` 二维码图片直接展示给用户扫码**，等用户回复「已确认」；
  3. 再执行 `douyin-open-cli auth login --complete` 完成核验。

---

## 操盘手自动连招（直接交付明天能拍的选题与脚本）

完整交付模板见 [references/workflows.md](references/workflows.md)：

- **连招 A · 起号抄爆款连招**（约 `$0.021`–`$0.030`）：
  1. 跑 `python3 "$SKILL_DIR/scripts/radar.py" --mode low-fan --limit 10` 捞高爆粉比低粉爆款；
  2. 挑 Top 2–3 条串跑 `python3 "$SKILL_DIR/scripts/breakdown.py" --item-id <id> --comments`；
  3. **直接交付**：「今日可直接跟拍的 3 个选题 + 每条前 3 秒开场白 + 评论区高赞痛点切入」。
- **连招 B · 对标截流连招**（约 `$0.036`）：
  1. 跑 `python3 "$SKILL_DIR/scripts/competitor.py" --query "<对标账号>" --count 20 --with-fans` 拿点赞中位数、Top 5 爆款与**粉丝近 3 天热搜词**；
  2. 对 Top 2 爆款串跑 `breakdown.py`；
  3. **直接交付**：「对标爆款公式 + 借他粉丝近 3 天热搜词改写的 5 个高命中截流选题」。
- **连招 C · 收藏夹爆款批量拆解连招**（CLI 免费拉列表 + 按需拆解）：
  1. 跑 `python3 "$SKILL_DIR/scripts/creator_ops.py" favorites --count 20 --with-play-stats` 把平时手机收藏的爆款按真实播放量排出来；
  2. 挑真实播放最高的 2 条串跑 `breakdown.py --item-id <id> --comments --download --transcribe` 出完整口播稿与改写脚本。

---

## 5 大高频命令速查

```sh
# 1. 单条爆款深度拆解（真实播放量 + 互动率 + 评论/楼中楼/词云 + 可选无水印转写）
python3 "$SKILL_DIR/scripts/breakdown.py" --input "<抖音分享链接或口令>" --comments --comment-words
python3 "$SKILL_DIR/scripts/breakdown.py" --item-id <作品ID> --comments --reply-comment-id <一级评论ID>
python3 "$SKILL_DIR/scripts/breakdown.py" --item-id <作品ID> --download --transcribe

# 2. 对标账号商业级深拆（热榜 + 中小号全量用户搜索兜底 + 粉丝热搜词/画像/相似账号）
python3 "$SKILL_DIR/scripts/competitor.py" --query "影视飓风" --count 20 --with-fans
python3 "$SKILL_DIR/scripts/competitor.py" --query "花叔" --count 10
python3 "$SKILL_DIR/scripts/competitor.py" --query "影视飓风" --count 20 --with-fans --portrait-options 2,3,6

# 3. 热点、起号与全站搜索雷达（低粉榜 / 高完播 / 实时指数 / 搜视频 / 搜图文 / 搜下拉长尾词）
python3 "$SKILL_DIR/scripts/radar.py" --mode low-fan --limit 10 --date-window 24
python3 "$SKILL_DIR/scripts/radar.py" --mode hot-topic --limit 15
python3 "$SKILL_DIR/scripts/radar.py" --mode keyword --keyword "AI编程" --limit 10
python3 "$SKILL_DIR/scripts/radar.py" --mode image-text --keyword "副业" --limit 10
python3 "$SKILL_DIR/scripts/radar.py" --mode suggest --keyword "出海增长" --limit 10

# 4. 高清无水印原片与元数据下载（可选本地 Whisper 离线转写）
python3 "$SKILL_DIR/scripts/download.py" --input "<抖音分享链接或ID>" --output-dir ./output/downloads --transcribe

# 5. 个人收藏夹导入 + 个人作品复盘 + 本地成片发布前质检
python3 "$SKILL_DIR/scripts/creator_ops.py" favorites --count 20 --with-play-stats
python3 "$SKILL_DIR/scripts/creator_ops.py" review --count 20 --with-play-stats
python3 "$SKILL_DIR/scripts/creator_ops.py" preflight-publish --file ./demo.mp4 --title "最终标题 #话题"
```

> 所有脚本均支持 `--json`（供 Agent 精确二次分析）、`--max-usd <金额>`（单次预算熔断，默认 `$0.20`，`0`=不限）和 `--no-beatapi`（强制纯免费模式运行）。

## 参考文档

- 官方 CLI v1.0.12 变更对照、BeatAPI 317 接口透明参考费率与路由策略：见 [references/cli-vs-api.md](references/cli-vs-api.md)
- 5 大工作流与 3 大自动连招交付模板：见 [references/workflows.md](references/workflows.md)
- 实测接口行为、字段坑点与兜底策略：见 [references/experience.md](references/experience.md)

## 安全与透明红线

1. **纯只读数据与本地质检**：官方 CLI v1.0.10–1.0.12 已下线自动投稿/评论写入/AI 分身；本工具专注只读数据洞察与本地成片质检，不代持账号 Cookie，不触碰账号风控写操作，底层 `DouyinCLIClient.run_readonly()` 严格拦截任何非只读命令与 `--yes`。
2. **费用透明 + 预算熔断**：凡调用 BeatAPI，必在输出 JSON 和可读报告中如实展示本次总费用（`price_usd`）及逐条调用记录；单次运行默认 `$0.20` 预算熔断。
3. **凭据零泄露**：BeatAPI Key 按 `BEATAPI_API_KEY` 环境变量 → `~/.config/douyin-pro-skill/beatapi_key`（`0600`）→ macOS Keychain（`service=beatapi-api-key, account=beatapi-social-media`）顺序只读读取，严禁打印、落盘明文日志或写入命令历史。
