# 6 大实战工作流：Agent 分析框架与输出模板

使用 `douyin-pro-skill` 时，脚本负责可靠取数与指标计算，Agent 负责按下列框架把原始数据翻译成**操盘手能直接落地的选题、脚本与优化动作**。

---

## 工作流 1：单条爆款深度拆解 (`scripts/breakdown.py`)

**适用场景**：老板或创作者丢来一条抖音分享口令、短链或作品 ID，要求“拆解它为什么爆、口播怎么改写”。

1. **取数命令**：
   ```sh
   python3 scripts/breakdown.py --input "<抖音分享链接或口令>" --comments
   # 默认极速拆解（不下载原片，省去 $0.015，仅花约 $0.009 拿详情与真实播放量）：
   python3 scripts/breakdown.py --item-id <作品ID>
   # 显式下载无水印原片并本地 Whisper 离线转写：
   python3 scripts/breakdown.py --item-id <作品ID> --download --transcribe
   # 仅在官方 CLI 返回 28001007 缺文稿时自动下载原片兜底：
   python3 scripts/breakdown.py --item-id <作品ID> --auto-fallback-download --transcribe
   ```
2. **Agent 拆解输出模板**：
   - **流量定性**：结合真实播放量、赞播比、藏赞比（干货留存信号）、转赞比（情绪/社交货币信号）判断它靠什么推流。
   - **前 3 秒钩子**：拆开场第一句/第一个画面如何制造反差或悬念。
   - **结构节奏**：按「钩子 → 痛点/冲突 → 核心论证/演示 → 结尾转化」拆出时间轴。
   - **评论区隐藏选题**：从高赞评论提炼观众最常问的问题与吐槽点，直接转成下一条跟拍选题。

---

## 工作流 2：对标账号商业级深拆 (`scripts/competitor.py`)

**适用场景**：调研竞品或行业标杆，搞清楚“它到底靠什么内容稳定起量、它的粉丝最近 3 天在搜什么”。

1. **取数命令**：
   ```sh
   python3 scripts/competitor.py --query "影视飓风" --count 20 --with-fans
   # 指定多个画像维度（如 2性别 + 3年龄 + 6城市线级）：
   python3 scripts/competitor.py --query "影视飓风" --count 20 --with-fans --portrait-options 2,3,6
   # 直接用主页链接或 sec_uid：
   python3 scripts/competitor.py --url "https://www.douyin.com/user/..." --with-fans --with-play-stats
   ```
2. **Agent 拆解输出模板**：
   - **稳定度诊断**：看「点赞中位数」而非单条最高赞，结合爆款率（>=2x 中位数）判断是靠体系稳定输出还是纯靠运气单爆。
   - **内容护城河**：对比 Top 5 爆款的共同句式、时长区间、高频话题和藏赞比。
   - **截流选题池**：把「粉丝近 3 天热搜词」+「兴趣话题」直接改写成 5 个高命中选题（借对标粉丝的真实搜索需求做内容）。
   - **对标矩阵扩张**：从「粉丝还关注的相似对标」挑选 3 个中腰部账号继续下钻。

---

## 工作流 3：真热点与起号雷达 (`scripts/radar.py`)

**适用场景**：新号冷启动找可复制爆款模板，或每天早会扫一遍抖音最新起量风向。

1. **取数命令**：
   ```sh
   python3 scripts/radar.py --mode low-fan --limit 10 --date-window 24
   python3 scripts/radar.py --mode high-play --limit 10
   python3 scripts/radar.py --mode hot-topic --limit 15
   python3 scripts/radar.py --mode keyword --keyword "AI工具" --limit 10
   ```
2. **Agent 分析重点**：
   - 在 **低粉爆款榜** 中优先挑「粉丝 < 5 万、爆粉比 > 100x」的条目——这类爆款不靠大号历史权重，说明**题材或结构本身自带极强推荐杠杆**，最适合小号抄结构起号。
   - 结合 **抖音实时热点指数** 区分「泛娱乐蹭热点」与「垂直行业可转化话题」。

---

## 工作流 4：无水印高清原片与元数据归档 (`scripts/download.py`)

**适用场景**：为剪辑拉片、镜头拆解或离线 Whisper 字幕提取下载干净原片。

```sh
python3 scripts/download.py --input "<抖音分享链接>" --output-dir ./output/ref
python3 scripts/download.py --item-ids "id1,id2" --transcribe
```
- 自动执行 `ffprobe` 校验分辨率、时长、音视频编码，并保存同目录 `.meta.json` 追溯来源与单次费用。

---

## 工作流 5：个人复盘 + 安全投稿预检 + 评论防重回 (`scripts/creator_ops.py`)

**适用场景**：复盘自己账号、准备安全发一条新视频、或针对某条高价值评论拟稿回复。

```sh
# 1. 复盘自己最近 20 条作品（可选 --with-play-stats 补全真实播放量）
python3 scripts/creator_ops.py review --count 20

# 2. 投稿前安检：校验视频编码、按上行带宽预估是否触发 CLI 120s 超时、生成 publish.json（默认 private_status=1 仅自己可见）
python3 scripts/creator_ops.py preflight-publish \
  --file /path/to/video.mp4 \
  --title "你的最终标题 #话题" \
  --upload-mbps 15 \
  --out ./publish.json

# 3. 单条评论/回复防重检查（绝不自动发送，严禁批量刷评）
python3 scripts/creator_ops.py comment-guard \
  --video-id 7481234567890123456 \
  --comment-id 7489999999999999999 \
  --draft "感谢提问，完整步骤我整理在主页置顶了。"
```
- **安全门禁**：脚本永远停在 `STOPPED_BEFORE_WRITE`，必须由用户亲自查看文件、封面、标题、可见范围与回复对象后，手动复制确认命令执行。

---

## 工作流 6：官方 1.0.6 AI 分身与自建卡片分身助手 (`scripts/avatar_guide.py`)

**适用场景**：创作者想开通抖音官方 AI 分身（评论/AI 聊天/私聊），或升级 1.0.6 的 `high-code-avatar` 自建代码分身返回服务卡/小程序卡/商品卡。

```sh
python3 scripts/avatar_guide.py status
python3 scripts/avatar_guide.py plan --mode official
python3 scripts/avatar_guide.py plan --mode custom-card
```
- 回复用户时统一使用“官方托管”与“自己写代码定制”，场景统一称呼为“评论 / AI 聊天 / 私聊”，不暴露内部 `voice_id`，不代签法律协议，不试探群聊场景。

---

## 操盘手自动连招工作流（直接交付明天能拍的选题与脚本）

### 连招 A：起号抄爆款连招（低粉爆款榜 → 串拆 Top 2–3 → 直接出跟拍脚本）

**触发口语**：“我要起一个 XX 赛道新号，帮我找今天最容易抄的爆款并给 3 个开场白”

1. **Step 1 · 捞低粉爆款样本**（`$0.003`）：
   ```sh
   python3 "$SKILL_DIR/scripts/radar.py" --mode low-fan --limit 10 --date-window 24 --json
   ```
   - 筛选规则：优先选「粉丝 < 5 万且爆粉比 > 100x」或与用户赛道结构可迁移的 Top 2–3 条 `item_id`。
2. **Step 2 · 串跑单条深拆**（每条 `$0.009`，默认不下载原片）：
   ```sh
   python3 "$SKILL_DIR/scripts/breakdown.py" --item-id <TOP1_ID>
   python3 "$SKILL_DIR/scripts/breakdown.py" --item-id <TOP2_ID>
   ```
   - 如需口播逐字稿且 CLI 缺文稿，再由用户决定是否对其中 1 条加 `--download --transcribe`。
3. **Step 3 · Agent 交付模板**：
   - **今日 3 个可直接跟拍选题**（标明借鉴自哪条低粉爆款、原爆粉比/转赞比/藏赞比）；
   - **每条前 3 秒黄金开场白**（结合用户赛道改写，去 AI 味、直接可念）；
   - **30–45 秒主体结构**（钩子 → 反差/实操 → 结尾评论区诱导词）；
   - 末尾汇总本次连招总费用（通常 `$0.021`–`$0.030`）。

### 连招 B：对标截流连招（全量对标 + 粉丝近 3 天热搜词 → 串拆 Top 2 → 5 个截流选题）

**触发口语**：“帮我深拆 XX 对标账号，顺便按他粉丝最近搜的词给我出 5 个截流选题”

1. **Step 1 · 免扫码拉全量作品与粉丝热搜词**（`$0.018`）：
   ```sh
   python3 "$SKILL_DIR/scripts/competitor.py" --query "<对标账号>" --count 20 --with-fans --json
   ```
   - 自动拿：点赞中位数、爆款率、Top 5 爆款 `aweme_id`、粉丝近 3 天热搜词、粉丝画像与相似对标。
2. **Step 2 · 串跑 Top 2 爆款深拆**（`$0.018`）：
   ```sh
   python3 "$SKILL_DIR/scripts/breakdown.py" --item-id <TOP1_AWEME_ID>
   python3 "$SKILL_DIR/scripts/breakdown.py" --item-id <TOP2_AWEME_ID>
   ```
3. **Step 3 · Agent 交付模板**：
   - **对标爆款公式拆解**：稳定底盘（点赞中位数）+ 爆款触发因子（赞播比/藏赞比/转赞比谁最高）+ 固定母题结构；
   - **5 个高命中截流选题**：逐一锚定「粉丝近 3 天热搜词」中的高分热词，给出「选题标题 + 切入角度 + 前 3 秒开场白」；
   - **对标矩阵延伸**：从相似对标中挑出 2–3 个适合继续深挖的同赛道中腰部账号；
   - 末尾汇总本次连招总费用（通常约 `$0.036`）。
