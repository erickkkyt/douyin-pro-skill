# 5 大实战工作流与 3 大自动连招：Agent 分析框架与输出模板

使用 `douyin-pro-skill` 时，脚本负责可靠取数与指标计算，Agent 负责按下列框架把原始数据翻译成**操盘手能直接落地的选题、脚本与优化动作**。

---

## 工作流 1：单条爆款深度拆解 (`scripts/breakdown.py`)

**适用场景**：老板或创作者丢来一条抖音分享口令、短链或作品 ID，要求“拆解它为什么爆、评论区痛点是什么、口播怎么改写”。

1. **取数命令**：
   ```sh
   # 1) 默认极速拆解（本地 302 零成本解短链，不下原片省 $0.015，仅花约 $0.009 拿详情与真实播放量）：
   python3 "$SKILL_DIR/scripts/breakdown.py" --input "<抖音分享链接或口令>"
   # 2) 同步拉取高赞评论 + 评论区热词词云权重（精准抓受众痛点）：
   python3 "$SKILL_DIR/scripts/breakdown.py" --input "<抖音分享链接或口令>" --comments --comment-words
   # 3) 追查某条高赞评论下的楼中楼争论：
   python3 "$SKILL_DIR/scripts/breakdown.py" --item-id <作品ID> --comments --reply-comment-id <一级评论ID>
   # 4) 提取他人爆款完整口播逐字稿（无水印原片直下 + 本地 Whisper 离线转写）：
   python3 "$SKILL_DIR/scripts/breakdown.py" --item-id <作品ID> --download --transcribe
   ```
2. **Agent 拆解输出模板**：
   - **流量定性**：结合真实播放量、赞播比、藏赞比（干货留存信号）、转赞比（情绪/社交货币信号）判断它靠什么推流。
   - **前 3 秒钩子**：拆开场第一句/第一个画面如何制造反差或悬念。
   - **结构节奏**：按「钩子 → 痛点/冲突 → 核心论证/演示 → 结尾转化」拆出时间轴。
   - **评论区隐藏选题**：结合高赞评论、楼中楼争议和评论词云，提炼观众最常问的问题与槽点，直接转成下一条跟拍选题。

---

## 工作流 2：对标账号商业级深拆 (`scripts/competitor.py`)

**适用场景**：调研竞品或行业标杆，搞清楚“它到底靠什么内容稳定起量、它的粉丝最近 3 天在搜什么”。

1. **取数命令**：
   ```sh
   python3 "$SKILL_DIR/scripts/competitor.py" --query "影视飓风" --count 20 --with-fans
   # 指定多个画像维度（2性别 + 3年龄 + 6城市线级）：
   python3 "$SKILL_DIR/scripts/competitor.py" --query "影视飓风" --count 20 --with-fans --portrait-options 2,3,6
   # 直接用主页链接或 sec_uid：
   python3 "$SKILL_DIR/scripts/competitor.py" --url "https://www.douyin.com/user/..." --with-fans --with-play-stats
   ```
2. **Agent 拆解输出模板**：
   - **稳定度诊断**：看「点赞中位数」而非单条最高赞，结合爆款率（>=2x 中位数）判断是靠体系稳定输出还是纯靠运气单爆。
   - **内容护城河**：对比 Top 5 爆款的共同句式、时长区间、高频话题和藏赞比。
   - **截流选题池**：把「粉丝近 3 天热搜词」+「兴趣话题」直接改写成 5 个高命中选题。
   - **对标矩阵扩张**：从「粉丝还关注的相似对标」挑选 3 个中腰部账号继续下钻。

---

## 工作流 3：起号榜单与全站搜索雷达 (`scripts/radar.py`)

**适用场景**：新号冷启动找可复制爆款模板、按行业关键词全站搜视频或图文、挖抖音下拉长尾搜索词。

```sh
python3 "$SKILL_DIR/scripts/radar.py" --mode low-fan --limit 10 --date-window 24
python3 "$SKILL_DIR/scripts/radar.py" --mode high-play --limit 10
python3 "$SKILL_DIR/scripts/radar.py" --mode hot-topic --limit 15
python3 "$SKILL_DIR/scripts/radar.py" --mode keyword --keyword "AI工具" --limit 10
python3 "$SKILL_DIR/scripts/radar.py" --mode image-text --keyword "副业" --limit 10
python3 "$SKILL_DIR/scripts/radar.py" --mode suggest --keyword "出海增长" --limit 10
```

**Agent 分析重点**：
- 在 **低粉爆款榜** 中优先挑「粉丝 < 5 万、爆粉比 > 100x」的条目——说明题材或结构本身自带极强推荐杠杆；
- 结合 **全站视频/图文搜索** 与 **下拉推荐长尾词**，直接锁定用户正在主动搜的高意图选题。

---

## 工作流 4：无水印高清原片与元数据归档 (`scripts/download.py`)

**适用场景**：为剪辑拉片、镜头拆解或离线 Whisper 字幕提取下载干净原片。

```sh
python3 "$SKILL_DIR/scripts/download.py" --input "<抖音分享链接>" --output-dir ./output/ref
python3 "$SKILL_DIR/scripts/download.py" --item-ids "id1,id2" --transcribe
```
- 自动执行 `ffprobe` 校验分辨率、时长、音视频编码，并保存同目录 `.meta.json` 追溯来源与单次费用。

---

## 工作流 5：收藏夹爆款导入 + 个人作品复盘 + 本地成片质检 (`scripts/creator_ops.py`)

**适用场景**：把手机刷抖音随手收藏的对标爆款批量导出拆解、复盘自己最近作品、或在去 `creator.douyin.com` 发视频前先做一次离线成片质检。

```sh
# 1. 免费导出自己抖音收藏夹爆款清单（可选 --with-play-stats 批量补真实播放量，按播放挑重点拆解）
python3 "$SKILL_DIR/scripts/creator_ops.py" favorites --count 20 --with-play-stats

# 2. 复盘自己最近 20 条作品（可选 --with-play-stats 补全真实播放量）
python3 "$SKILL_DIR/scripts/creator_ops.py" review --count 20 --with-play-stats

# 3. 纯本地成片发布前质检（ffprobe 校验编码、分辨率、时长、体积与标题字数）
python3 "$SKILL_DIR/scripts/creator_ops.py" preflight-publish --file /path/to/video.mp4 --title "你的最终标题 #话题"
```

---

## 3 大操盘手自动连招（直接交付明天能拍的选题与脚本）

### 连招 A：起号抄爆款连招（低粉爆款榜 → 串拆 Top 2–3 → 直接出跟拍脚本）

1. `python3 "$SKILL_DIR/scripts/radar.py" --mode low-fan --limit 10 --date-window 24 --json`（`$0.003`）
2. 选「粉丝 < 5 万且爆粉比 > 100x」Top 2–3 条串跑 `breakdown.py --item-id <id> --comments`；
3. **直接交付**：「今日 3 个可直接跟拍选题 + 每条前 3 秒黄金开场白 + 30–45 秒主体结构 + 评论区诱导词」，末尾汇总总费用。

### 连招 B：对标截流连招（全量对标 + 粉丝近 3 天热搜词 → 串拆 Top 2 → 5 个截流选题）

1. `python3 "$SKILL_DIR/scripts/competitor.py" --query "<对标账号>" --count 20 --with-fans --json`（`$0.018`）
2. 对 Top 2 爆款串跑 `breakdown.py --item-id <id>`；
3. **直接交付**：「对标爆款公式 + 锚定粉丝近 3 天热搜词的 5 个截流选题与前 3 秒开场白 + 相似中腰部对标推荐」，末尾汇总总费用。

### 连招 C：收藏夹爆款批量拆解连招（CLI 免费导收藏 → 选高播 → 拆解改写）

1. `python3 "$SKILL_DIR/scripts/creator_ops.py" favorites --count 20 --with-play-stats`（CLI 导出 `$0.000`，可选补真实播放量）；
2. 挑真实播放最高或与当前赛道最匹配的 1–2 条，串跑 `breakdown.py --item-id <id> --comments --download --transcribe`；
3. **直接交付**：「收藏夹爆款真实流量复盘 + 逐字稿结构拆解 + 适配自己账号的口播改写版」。
