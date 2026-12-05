# 官方 CLI v1.0.12 vs BeatAPI 317 接口能力对照与透明参考费率

抖音官方 `douyin-open-cli` 已在 `v1.0.10–1.0.12` 中大幅收缩能力（且启用 24 小时强制自动升级并在服务端关停旧接口）。本工具箱以 **BeatAPI Social Data（317 个抖音商业接口，统一端点 `POST https://api.beatapi.io/v1/social-data/call`）** 完整接管全部公开数据读取、全站搜索与竞品洞察，同时保留官方 CLI 残存的免费个人只读能力。

---

## 一、实测能力对照矩阵（2026-12-05 真机核验）

| 能力维度 | 官方 `douyin-open-cli v1.0.12`（免费） | `douyin-pro-skill`（BeatAPI 317 接口 + 本地工具链） |
| --- | --- | --- |
| **站内搜索（搜视频 / 搜图文 / 搜用户 / 下拉推荐词）** | ❌ 整组 `search` 已删，服务端报 `28001056` 已下线 | ✅ 全站视频搜索 `fetch_video_search_v1/v2` + 图文搜索 `fetch_image_search_v3` + 全量用户搜索 `fetch_user_search` + 搜索下拉词 `fetch_search_suggest` |
| **公开作品详情 (`video get`)** | ❌ 命令已删除 | ✅ 免扫码调用 `douyin.app.v3.fetch_one_video` 拿完整作品元数据 |
| **真实播放量 & 真实互动率** | ❌ 官方接口不返回公开作品播放量与互动率 | ✅ 自动调用 `douyin.xingtu_v2.get_item_play_count` / `multi_get_item_stats` 补全 `watch_cnt` 与 `interact_rate` |
| **作品口播文稿 / 逐字稿** | ⚠️ `video text` 服务端硬锁「只能查自己的视频」（`28001007`），连自己收藏的他人视频都拒查 | ✅ 自己视频可免费走 CLI；**任意他人公开爆款**通过 `fetch_video_high_quality_play_url` 无水印直下 + 本地 `ffmpeg` + `whisper-cli` 离线出 `.txt` / `.srt` 逐字稿 |
| **公开评论、楼中楼与评论词云** | ❌ 整个 `comment` 分组在 v1.0.12 全删 | ✅ `fetch_video_comments`（一级高赞评论）+ `fetch_video_comment_replies`（楼中楼回复）+ `billboard.fetch_hot_comment_word_list`（评论热词词云权重） |
| **对标账号全量主页作品** | ❌ 仅能查自己作品，无法跨账号 | ✅ 免扫码 `fetch_user_post_videos` 拉任意对标完整主页作品，算点赞中位数、爆款率与互动结构 |
| **粉丝近 3 天热搜词 & 8 维画像** | ❌ 无接口 | ✅ 拉对标账号粉丝近 3 天热搜词、8 维粉丝画像（性别/年龄/地域/手机价位等）、兴趣话题与相似对标 |
| **起号商业榜单** | ❌ 无接口 | ✅ 低粉爆款榜、高完播率榜、高涨粉率榜、抖音实时热点指数榜 |
| **无水印高清原片下载** | ❌ 不支持 | ✅ 高清无水印原片直下 + 自动 `ffprobe` 校验分辨率/时长/码率 |
| **个人作品列表 & 个人收藏夹** | ✅ 仅剩的免费只读能力（`video list` / `user favorites`） | ✅ 0 元复用，已适配 v1.0.12 `ItemInfo.BaseInfo` 新结构；支持一键导出抖音收藏夹爆款清单并可选批量补真实播放量 |
| **写操作（自动投稿 / 本人代回评论 / AI 分身）** | ❌ 已在 v1.0.10–1.0.12 全面移除 | ⚪ 商业数据 API 不触碰账号写操作；本地提供纯离线 `ffprobe` 发布前成片质检，发布/回复走 `creator.douyin.com` |

---

## 二、本工具箱已封装的 BeatAPI 抖音高频接口与透明参考费率

> 以下单价来自实测 `usage.price_usd` 返回值；每次调用后工具箱均会在 JSON 与可读报告底部**如实累计并打印本次精确消费**，且默认带 `$0.20` 单次预算熔断（`--max-usd` 可调）。

| Action ID | 用途 | 典型单次费用 (USD) |
| --- | --- | --- |
| `douyin.billboard.fetch_hot_total_low_fan_list` | 低粉爆款榜（起号找爆款金矿） | `$0.003` |
| `douyin.billboard.fetch_hot_total_high_play_list` | 高完播率榜 | `$0.003` |
| `douyin.billboard.fetch_hot_total_high_fan_list` | 高涨粉率榜 | `$0.003` |
| `douyin.index.fetch_current_hot_topic` | 抖音实时热点指数榜 | `$0.003` |
| `douyin.search.fetch_video_search_v1` / `v2` | 全站抖音视频关键词搜索（补齐官方下线的 V3 搜视频） | `$0.030`（实测） |
| `douyin.search.fetch_image_search_v3` | 全站抖音图文关键词搜索（补齐官方下线的搜图文） | `$0.030`（实测） |
| `douyin.search.fetch_search_suggest` | 抖音搜索下拉推荐长尾词 | `$0.030`（实测） |
| `douyin.billboard.fetch_hot_account_search_list` | 按昵称/关键词搜索热榜账号拿 `sec_uid` | `$0.003` |
| `douyin.search.fetch_user_search` / `v2` | 全量抖音用户搜索（补齐官方下线的搜用户，覆盖中小/垂类号） | 以接口回显 `price_usd` 为准 |
| `douyin.app.v3.fetch_user_post_videos` | 免扫码拉任意对标主页作品列表（每页最多 20 条） | `$0.003` |
| `douyin.billboard.fetch_hot_account_fans_interest_search_list` | 对标粉丝近 3 天热搜词 | `$0.003` |
| `douyin.billboard.fetch_hot_account_fans_portrait_list` | 对标粉丝画像（支持 1~8 维单选） | `$0.003` / 维 |
| `douyin.billboard.fetch_hot_account_fans_interest_topic_list` | 对标粉丝近 3 天兴趣话题 | `$0.003` |
| `douyin.billboard.fetch_hot_account_fans_interest_account_list` | 对标粉丝还关注的相似账号 | `$0.003` |
| `douyin.app.v3.fetch_one_video` / `fetch_one_video_by_share_url` | 单条公开作品完整详情（补齐官方下线的 `video get`） | `$0.003` |
| `douyin.app.v3.fetch_video_comments` | 单条作品高赞一级评论（补齐官方下线的 `comment list`） | `$0.003` |
| `douyin.app.v3.fetch_video_comment_replies` | 单条评论楼中楼回复（补齐官方下线的 `comment reply-list`） | `$0.003` |
| `douyin.billboard.fetch_hot_comment_word_list` | 单条作品评论区热词词云权重 | `$0.003` |
| `douyin.xingtu_v2.get_item_play_count` | 单条作品真实播放量 & 真实互动率 | `$0.006` |
| `douyin.xingtu_v2.multi_get_item_stats` | 批量查询最多 20 条作品真实播放量与互动率 | 按批计费 |
| `douyin.app.v3.fetch_video_high_quality_play_url` | 高清无水印原片直链与体积信息 | `$0.015` |
| `douyin.web.get_sec_user_id` / `douyin.web.get_aweme_id` | 从分享链接提取 `sec_uid` / `aweme_id`（本地 302 解析失败时兜底） | `$0.003` |

> BeatAPI Social Data 共收录 **317 个抖音接口**（涵盖 `douyin.web` 55、`douyin.index` 51、`douyin.xingtu_v2` 50、`douyin.app` 38、`douyin.billboard` 31、`douyin.xingtu` 23、`douyin.search` 22、`douyin.creator` 17、`douyin.douplus` 16、`douyin.creator_v2` 14）。上述 22 个高频核心接口已开箱封装；其余接口均可通过同一 `POST /v1/social-data/call` 端点按需调用。

---

## 三、路由与降级决策树

1. **个人作品复盘 / 个人收藏夹导入 / 本地成片发布前质检**：`$0.000`，直接走免费 CLI 或纯离线 `ffprobe`；复盘和收藏夹均支持可选 `--with-play-stats` 联动 BeatAPI 补全真实播放量。
2. **拆单条爆款 (`breakdown.py`)**：
   - 先 0 成本本地 302 解析短链提取 `item_id`；
   - 若官方 CLI 已登录，尝试免费拉 `video text`（仅当目标是你自己发布的视频时可 0 元拿文稿；若为他人视频则自动识别「只能查自己的视频」）；
   - 通过 BeatAPI 拉取公开作品详情、星图真实播放量与互动率，以及按需拉取高赞评论（`--comments`）、楼中楼（`--reply-comment-id`）与评论词云（`--comment-words`）；
   - **默认不自动下载原片**（省 `$0.015`）；需要提取他人爆款逐字稿或保存素材时，显式传 `--download --transcribe` 或 `--auto-fallback-download --transcribe`。
3. **拆对标账号 (`competitor.py`)**：免扫码走 BeatAPI（热榜库优先 + 中小号自动兜底全量用户搜索 `fetch_user_search`）拉取完整主页与粉丝洞察。
4. **看热点与全站搜索 (`radar.py`)**：全量走 BeatAPI（低粉/高完播/高涨粉/实时指数 + 全站搜视频 `keyword` + 全站搜图文 `image-text` + 搜索下拉推荐词 `suggest`）。
