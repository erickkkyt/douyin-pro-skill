# 实测接口行为、踩坑与兜底策略（CLI 1.0.6 + BeatAPI）

本文档记录 `douyin-open-cli 1.0.6` 与 BeatAPI Social Data 在真实环境联调中验证过的接口行为、字段坑点与兜底方案。

---

## 一、官方 `douyin-open-cli 1.0.6` 实测要点与踩坑

1. **约 20% 作品无可用文稿（`28001007` / `item_id not available`）**
   - 原因：部分纯画面/背景音乐/特定审核状态作品在官方 `video text` 接口未生成 `high_quality_text`。
   - 兜底：为避免无 CLI 登录态时隐性扣费 `$0.015` 和占用磁盘，`scripts/breakdown.py` 默认不自动下载原片；用户显式传 `--download --transcribe` 或 `--auto-fallback-download`（且确实触发 CLI `28001007`）时，才调用 `douyin.app.v3.fetch_video_high_quality_play_url` 下载高清无水印原片并可选本地 Whisper 离线出稿。
2. **大视频上传易触碰 ~120 秒超时**
   - 现象：官方 `video upload` 采用单次 multipart 上传，上行带宽偏低或文件体积偏大（例如 >120MB 且上行 8–10 Mbps）时可能超时并触发 `WRITE_OUTCOME_UNKNOWN`。
   - 兜底：`scripts/creator_ops.py preflight-publish` 按 `size_mb * 8 / upload_mbps` 预估上传时间，超过 90s 预警、超过 120s 直接输出 `ffmpeg` 压缩建议，且严禁在超时后自动重发写请求。
3. **自定义封面字段 `custom_cover_image_url` 不能填本地路径或外链**
   - 必须先执行 `douyin-open-cli video upload-image --file <封面图> --yes`，再将返回的 `image_id` 写入 `publish.json` 的 `custom_cover_image_url`。
4. **V3 搜索结果已带 `high_quality_text` 时不要重复调 `video text`**
   - `search video` 返回项中若已有非空 `high_quality_text`，直接复用即可，避免多余请求。
5. **1.0.6 `high-code-avatar` 自建卡片分身注意事项**
   - `high-code-avatar get` 返回 `Exists=false` 只说明未上传过自建代码包，不代表没有基础分身，判重仍须联合 `avatar biz list` + `avatar profile get`。
   - 自建代码包 ZIP 必须 <= **20 MiB**，核心文件位于根目录，**严禁打入 `node_modules` 或任何 API Key**。
   - 云端部署 (`DEPLOYING`) 一般需 3–5 分钟，必须等待 `Publish.Status == DEPLOYED` 后再执行 `avatar biz runtime update` 热切流。
   - CLI 仅开放「评论 (`comment`)、AI 聊天 (`format`)、私聊 (`im_doppe_single_chat`)」三个场景，**严禁试探群聊 (`im_group_chat`)**。

---

## 二、BeatAPI Social Data 抖音接口实测坑点

1. **账号搜索返回的 `user_id` 实际上就是 `sec_uid`**
   - 调用 `douyin.billboard.fetch_hot_account_search_list` 返回 `data.data.user_list[]`，其中每项的 `user_id`（形如 `MS4wLjABAAAA...`）可直接作为 `sec_user_id` / `sec_uid` 传入 `fetch_user_post_videos` 与粉丝洞察接口。
2. **部分对标主页用 `channel=normal` 拉不到最新作品**
   - `douyin.app.v3.fetch_user_post_videos` 默认 `channel="normal"`，少数账号可能返回空列表；`scripts/competitor.py` 在首页为空时会自动切换 `channel="lite"` 重试。
3. **粉丝画像返回三层嵌套结构**
   - `douyin.billboard.fetch_hot_account_fans_portrait_list` 返回体结构为 `data.data.portrait.portrait_data[]`，每项含 `name`（如 `male`/`female`）与 `value`（小数比例，如 `0.6901`）；`option` 参数对应 1=手机价格、2=性别、3=年龄、4=省份、5=城市、6=城市线级、7=手机品牌、8=兴趣标签。
4. **粉丝近 3 天兴趣话题响应包含长时序 `trends` 数组**
   - `douyin.billboard.fetch_hot_account_fans_interest_topic_list` 每项含 `challenge_base_info.challenge_name`、`avg_play_cnt`、`play_cnt` 以及近 90 天 `trends` 序列；`scripts/competitor.py` 默认裁剪冗余 `trends`，仅保留核心话题名与均播数据，避免撑爆 Agent 上下文。
5. **低粉爆款榜服务端可能动态过滤条目**
   - 请求 `page_size=5` 时，因服务端实时去重或过滤，实际返回可能为 4–5 条，属正常行为。
6. **星图播放量接口 (`xingtu_v2.get_item_play_count`)**
   - 正常返回 `data.item.stats`（含 `watch_cnt`, `like_cnt`, `comment_cnt`, `favorite_cnt`, `share_cnt`, `interact_rate`）；**注意这些字段可能以字符串形式返回**（如 `"11727000"`），`scripts/engine.py` 已统一通过 `to_int` / `to_float` 强转，避免数值比较或比例计算报 `TypeError`。
   - 极少数刚发布或未入星图库的小微作品可能无数据，脚本会自动降级保留 `app.v3` 互动数据并提示原因。

---

## 三、零凭据与安全红线设计

- **Key 读取顺序**：`BEATAPI_API_KEY` 环境变量 → macOS Keychain（`service=beatapi-api-key`, `account=beatapi-social-media`），代码中只读不打印、不写入日志或示例文件。
- **写操作硬拦截**：`scripts/engine.py` 中的 `DouyinCLIClient.run_readonly()` 对非只读子命令或任何含 `--yes` 的参数直接抛出 `WriteGuardError`，从底层杜绝 Agent 误发布、误评论或批量刷评。
