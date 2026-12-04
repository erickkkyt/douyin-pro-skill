# 官方 CLI 1.0.6 vs BeatAPI 317 接口能力边界与透明参考费率

本工具箱采用**双引擎路由策略**：能免费用官方 `douyin-open-cli` 解决的，优先免费走官方 CLI；官方 CLI 做不到、拿不全、或必须扫码却无法跨账号抓取的商业数据，按需调用 BeatAPI Social Data（统一端点 `POST https://api.beatapi.io/v1/social-data/call`）。

---

## 一、核心能力对比表

| 能力维度 | 仅官方 `douyin-open-cli 1.0.6`（免费） | `douyin-pro-skill` 双引擎（CLI + BeatAPI） |
| --- | --- | --- |
| **作品口播文稿 & 画面描述** | ✅ 免费（`video text`），但约 **20%** 作品返回 `28001007` 无文稿 | ✅ 优先免费 CLI；默认不下原片省 `$0.015`，加 `--download --transcribe` 或 `--auto-fallback-download` 按需触发无水印原片 + 本地 Whisper 兜底 |
| **真实播放量 & 真实互动率** | ❌ 官方接口不返回公开作品播放量与互动率 | ✅ 自动调用 `douyin.xingtu_v2.get_item_play_count` / `multi_get_item_stats` 补全 `watch_cnt` 与 `interact_rate` |
| **分享短链 / 口令直解** | ⚠️ 需先人工转成数字 `video-id` 且需扫码登录 | ✅ 自动解析 `v.douyin.com` 短链与口令，免登录拿完整作品详情 |
| **对标账号全量作品分析** | ❌ 仅能查自己作品（`video list`），对标只能靠 V3 搜索抽样 | ✅ **免扫码**通过 `fetch_user_post_videos` 拉任意对标完整主页作品，算点赞中位数、爆款率与互动结构 |
| **粉丝近 3 天热搜词 & 画像** | ❌ 无接口 | ✅ 拉对标账号粉丝近 3 天热搜词（选题金矿）、8 维粉丝画像（性别/年龄/地域/手机价位等）、兴趣话题与相似对标 |
| **起号雷达榜单** | ❌ 无商业榜单，仅支持 V3 关键词搜索 | ✅ 低粉爆款榜、高完播率榜、高涨粉率榜、抖音实时热点指数榜 + V3 关键词文稿聚类 |
| **无水印高清原片下载** | ❌ 不支持下载视频文件 | ✅ 高清无水印原片直下 + 自动 `ffprobe` 校验分辨率/时长/码率 |
| **原生投稿与评论互动** | ✅ 官方授权安全投稿、评论查询与回复 | ✅ 复用官方 CLI，额外增加 **120s 上传超时预检**、`publish.json` 停在发前一步、以及 **评论防重回拦截** |
| **AI 分身（含 1.0.6 自建卡片分身）** | ✅ 支持官方托管 & `high-code-avatar` 自建代码分身 | ✅ 只读一键体检 + 官方托管 / 自建卡片分身安全向导（绝不代签法律协议、绝不自动切流） |

---

## 二、常用 BeatAPI 抖音接口透明参考费率

> 以下单价来自实测 `usage.price_usd` 返回值；本工具箱每次调用后都会在 JSON 与可读报告底部**如实累计并打印本次精确消费**，未配置 `BEATAPI_API_KEY` 时始终为 `$0.000` 并自动降级。

| Action ID | 用途 | 典型单次费用 (USD) |
| --- | --- | --- |
| `douyin.billboard.fetch_hot_total_low_fan_list` | 低粉爆款榜（起号找爆款金矿） | `$0.003` |
| `douyin.billboard.fetch_hot_total_high_play_list` | 高完播率榜 | `$0.003` |
| `douyin.billboard.fetch_hot_total_high_fan_list` | 高涨粉率榜 | `$0.003` |
| `douyin.index.fetch_current_hot_topic` | 抖音实时热点指数榜 | `$0.003` |
| `douyin.billboard.fetch_hot_account_search_list` | 按昵称/关键词搜索热榜账号拿 `sec_uid` | `$0.003` |
| `douyin.search.fetch_user_search` / `v2` | 全量抖音用户搜索（中小/垂类号不在热榜库时自动兜底） | 以接口回显 `price_usd` 为准 |
| `douyin.search.fetch_video_search_v1` / `v2` | 全站抖音视频关键词搜索（未登录 CLI 时垂直行业词高命中） | `$0.030`（实测） |
| `douyin.app.v3.fetch_user_post_videos` | 免扫码拉任意对标主页作品列表（每页最多 20 条） | `$0.003` |
| `douyin.billboard.fetch_hot_account_fans_interest_search_list` | 对标粉丝近 3 天热搜词 | `$0.003` |
| `douyin.billboard.fetch_hot_account_fans_portrait_list` | 对标粉丝画像（支持 1~8 维单选） | `$0.003` / 维 |
| `douyin.billboard.fetch_hot_account_fans_interest_topic_list` | 对标粉丝近 3 天兴趣话题 | `$0.003` |
| `douyin.billboard.fetch_hot_account_fans_interest_account_list` | 对标粉丝还关注的相似账号 | `$0.003` |
| `douyin.app.v3.fetch_one_video` / `fetch_one_video_by_share_url` | 单条作品完整详情（支持 ID 或短链） | `$0.003` |
| `douyin.xingtu_v2.get_item_play_count` | 单条作品真实播放量 & 真实互动率 | `$0.006` |
| `douyin.xingtu_v2.multi_get_item_stats` | 批量查询最多 20 条作品播放量与互动率 | 按批计费 |
| `douyin.app.v3.fetch_video_high_quality_play_url` | 高清无水印原片直链与体积信息 | `$0.015` |
| `douyin.web.get_sec_user_id` / `douyin.web.get_aweme_id` | 从任意分享链接提取 `sec_uid` / `aweme_id` | `$0.003` |

> BeatAPI Social Data 平台共收录 **317 个抖音接口**（涵盖 App V3、Web、星图、热榜、抖音指数、搜索、评论、直播与电商数据）。上述 15 个高频接口已在本工具箱中按场景开箱封装；如需探索其余接口，可参考 BeatAPI 文档按相同 `POST /v1/social-data/call` 协议调用。

---

## 三、路由与降级决策树

1. **只做只读体检 / 投稿预检 / AI 分身路线规划**：`$0.000`，完全本地或只走免费 CLI。
2. **拆单条爆款 (`breakdown.py`)**：
   - CLI 已登录 → 先免费调 `video get` + `video text`；
   - 配置了 BeatAPI Key → 自动补 `get_item_play_count` 拿真实播放量与互动率，**默认绝不自动下载原片**（省去 `$0.015`）；仅当用户显式传 `--download` / `--transcribe`，或传 `--auto-fallback-download` 且确实触发 CLI `28001007` 缺文稿时，才调 `fetch_video_high_quality_play_url` 下载原片；
   - 未配 Key → 完整输出免费 CLI 已有结果，不报错崩溃，底部提示配 Key 可解锁哪些指标。
3. **拆对标账号 (`competitor.py`)**：
   - 配置了 BeatAPI Key → 优先热榜账号库定位，若搜空或未精确命中自动兜底 `douyin.search.fetch_user_search`（覆盖中小垂类号），再免扫码拉完整主页作品 + 中位数/爆款率分析 + 可选粉丝热搜词/画像/相似对标；
   - 未配 Key → 自动降级到免费 CLI V3 搜索样本，明确提示受限项。
4. **看热点起号 (`radar.py`)**：
   - 榜单模式 (`low-fan` / `high-play` / `high-fan` / `hot-topic`) → 走 BeatAPI；
   - 关键词模式 (`--mode keyword`) → CLI 已登录走免费 V3 搜索；未登录且有 BeatAPI Key 时优先走全站视频搜索 `douyin.search.fetch_video_search_v1`（及 `v2`），最后才兜底低粉榜关键词筛选。
