# 实测接口行为、踩坑与兜底策略（CLI v1.0.12 + BeatAPI）

本文档记录 `douyin-open-cli v1.0.12` 与 BeatAPI Social Data 在真实环境联调中验证过的接口行为、字段坑点与兜底方案。

---

## 一、官方 `douyin-open-cli v1.0.12` 实测要点与坑点

1. **强制自动升级与服务端接口下线（`err_no=28001056`）**
   - 官方 CLI 自带每 24 小时强制检测升级机制（`DOUYIN_OPEN_CLI_NO_UPDATE_CHECK` 已不再生效），旧版 `v1.0.6` 执行普通命令时会自动升至 `v1.0.12`；即使保留旧版二进制，调用 `search` 等旧接口也会被服务端直接拒绝并返回 `err_no=28001056`（`该能力API已下线，不再支持调用`）。
   - `v1.0.12` 仅保留 3 个只读业务命令：`video list`（自己作品）、`user favorites`（自己收藏夹）、`video text` / `video parse`（仅限自己视频）。
2. **`video text` 服务端硬限制为「只能查自己的视频」（`err_no=28001007`）**
   - 实测调用 `douyin-open-cli video text --video-id <他人视频ID>`（哪怕该视频已经在自己抖音收藏夹中）均返回 `err_no=28001007, err_msg="只能查自己的视频"`。
   - 兜底：`scripts/breakdown.py` 精确区分「只能查自己的视频」与「自己视频暂无文稿」；提取任意公开爆款口播逐字稿统一由 BeatAPI 高清无水印原片直下（`fetch_video_high_quality_play_url`）+ 本地 `ffmpeg` + `whisper-cli` 离线完成。
3. **`video list` 与 `user favorites` 返回嵌套结构 `ItemInfo.BaseInfo`**
   - `v1.0.12` 的 `video list` 返回 `data.data.AwemeList[]` 与 `data.data.ItemIds[]`，`user favorites` 返回 `data.data.Items[]` 与 `data.data.ItemIds[]`，每条作品核心字段位于 `ItemInfo.BaseInfo`（`Id`、`Desc`、`ItemTitle`、`CreateTime`）和 `ItemInfo.ShareInfo.Url`。
   - `scripts/engine.py` 中的 `extract_cli_video_items()` 与 `normalize_aweme()` 已原生兼容该嵌套结构，即使某条作品在 `AwemeList` 中被过滤，仍会保留 `ItemIds` 供后续补全。

---

## 二、BeatAPI Social Data 抖音接口实测坑点

1. **账号搜索返回的 `user_id` 实际上就是 `sec_uid`**
   - 调用 `douyin.billboard.fetch_hot_account_search_list` 返回 `data.data.user_list[]`，其中 `user_id`（形如 `MS4wLjABAAAA...`）可直接作为 `sec_user_id` / `sec_uid` 传入 `fetch_user_post_videos` 与粉丝洞察接口。
   - 中小或垂类账号不在热榜库时，`scripts/competitor.py` 会自动兜底调用全量用户搜索 `douyin.search.fetch_user_search`。
2. **部分对标主页用 `channel=normal` 拉不到最新作品**
   - `douyin.app.v3.fetch_user_post_videos` 默认 `channel="normal"`，少数账号可能返回空列表；`scripts/competitor.py` 在首页为空时会自动切换 `channel="lite"` 重试。
3. **粉丝画像返回三层嵌套结构**
   - `douyin.billboard.fetch_hot_account_fans_portrait_list` 返回 `data.data.portrait.portrait_data[]`，每项含 `name`（如 `male`/`female`）与 `value`（小数比例，如 `0.6901`）；`option` 对应 1=手机价格、2=性别、3=年龄、4=省份、5=城市、6=城市线级、7=手机品牌、8=兴趣标签。
4. **粉丝近 3 天兴趣话题响应包含长时序 `trends` 数组**
   - `scripts/competitor.py` 默认裁剪冗余 90 天 `trends`，仅保留核心话题名与均播数据，避免撑爆 Agent 上下文。
5. **评论与楼中楼接口的入参字段名不同**
   - `douyin.app.v3.fetch_video_comments` 作品 ID 参数为 `aweme_id`；而 `douyin.app.v3.fetch_video_comment_replies` 作品 ID 参数为 `item_id` + `comment_id`，`scripts/breakdown.py` 已按 schema 精确区分。
6. **星图播放量接口 (`xingtu_v2.get_item_play_count`)**
   - 返回的 `watch_cnt` / `like_cnt` / `interact_rate` 等字段可能为字符串形式，`scripts/engine.py` 已统一通过 `to_int` / `to_float` 强转；极少数刚发布或未入星图库的小微作品可能无数据，脚本会自动保留 `app.v3` 基础互动数据。

---

## 三、零凭据与安全红线设计

- **Key 读取顺序**：`BEATAPI_API_KEY` 环境变量 → `~/.config/douyin-pro-skill/beatapi_key`（`0600`）→ macOS Keychain（`service=beatapi-api-key`, `account=beatapi-social-media`），代码中只读不打印、不写入日志或示例文件。
- **只读白名单硬拦截**：`scripts/engine.py` 中的 `DouyinCLIClient.run_readonly()` 仅放行 `v1.0.12` 确认存在的 5 条只读 CLI 命令，对任何非只读子命令或含 `--yes` 的参数直接抛出 `WriteGuardError`。
