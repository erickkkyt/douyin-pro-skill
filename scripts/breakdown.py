#!/usr/bin/env python3
"""Workflow 1: Single viral Douyin video deep breakdown (dual-engine)."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine  # noqa: E402


MISSING_TEXT_CODES = {"28001007", "item_id not available"}
OWN_VIDEO_ONLY_MARKERS = ("只能查自己的视频",)


def _extract_cli_text(resp: dict[str, Any]) -> tuple[str | None, bool, bool, str | None]:
    """Return `(text, is_missing_or_restricted, own_video_only, reason)` from CLI `video text`."""
    raw_str = str(resp)
    if any(marker in raw_str for marker in OWN_VIDEO_ONLY_MARKERS):
        return (
            None,
            True,
            True,
            "官方 CLI v1.0.12 限制 `video text` 仅支持查询自己的视频（28001007）；拆解他人公开爆款逐字稿请加 `--download --transcribe` 或 `--auto-fallback-download --transcribe` 走 BeatAPI 无水印原片 + 本地 Whisper。",
        )
    if any(code in raw_str for code in MISSING_TEXT_CODES):
        return None, True, False, "官方 CLI 无可用文稿（28001007 / item_id not available）"
    data = resp.get("data")
    if isinstance(data, dict):
        inner = data.get("data") if isinstance(data.get("data"), dict) else data
        text = inner.get("high_quality_text") or inner.get("text") or data.get("high_quality_text") or data.get("text")
        if isinstance(text, str) and text.strip():
            return text.strip(), False, False, None
    if not resp.get("ok"):
        err = resp.get("error")
        msg = err.get("message") if isinstance(err, dict) else str(err or "CLI video text failed")
        return None, False, False, msg
    return None, True, False, "官方 CLI 返回空文稿"


def _extract_comment_words(resp: dict[str, Any], limit: int = 20) -> list[dict[str, Any]]:
    data = resp.get("data")
    rows: list[Any] = []
    if isinstance(data, dict):
        inner = data.get("data") if isinstance(data.get("data"), dict) else data
        for key in ("word_list", "comment_words", "list", "objs", "items"):
            cand = inner.get(key)
            if isinstance(cand, list) and cand:
                rows = cand
                break
    out: list[dict[str, Any]] = []
    for raw in rows[:limit]:
        if isinstance(raw, dict):
            word = str(raw.get("word") or raw.get("keyword") or raw.get("text") or raw.get("name") or "").strip()
            if not word:
                continue
            out.append(
                {
                    "word": word,
                    "weight": raw.get("weight") or raw.get("score") or raw.get("count") or raw.get("hot_value"),
                }
            )
    return out


def run_breakdown(
    *,
    raw_input: str | None = None,
    item_id: str | None = None,
    no_download: bool = False,
    force_download: bool = False,
    auto_fallback_download: bool = False,
    do_transcribe: bool = False,
    with_comments: bool = False,
    reply_comment_id: str | None = None,
    with_comment_words: bool = False,
    output_dir: str | None = None,
    max_usd: float | None = None,
    disable_beatapi: bool = False,
    cli: engine.DouyinCLIClient | None = None,
    api: engine.BeatAPIClient | None = None,
) -> dict[str, Any]:
    cli = cli or engine.DouyinCLIClient()
    tracker = api.tracker if api is not None else engine.CostTracker(max_usd=max_usd)
    if api is not None and max_usd is not None:
        tracker.max_usd = engine.resolve_max_usd(max_usd)
    api = api or engine.BeatAPIClient(tracker=tracker, max_usd=max_usd, disabled=disable_beatapi)

    cli_auth = cli.auth_status()
    cli_ready = bool(cli_auth["installed"] and cli_auth["logged_in"])

    notes: list[str] = []
    budget_tripped = False
    try:
        target = engine.resolve_aweme_target(raw_input=raw_input, item_id=item_id, api=api)
    except engine.BudgetLimitError as exc:
        budget_tripped = True
        notes.append(str(exc))
        target = {
            "item_id": engine.extract_item_id(item_id or "") or engine.extract_item_id(raw_input or ""),
            "share_url": engine.extract_url(raw_input or ""),
            "resolved_via": None,
            "share_detail_response": None,
        }
    resolved_id = target["item_id"]
    share_url = target["share_url"]
    if target.get("resolved_via") == "local_302":
        notes.append("已通过本地 302 跳转 0 成本解析出作品 ID（省去短链解析 API 费用）。")
    engines_used: list[str] = []
    video_info: dict[str, Any] = {}
    transcript: dict[str, Any] = {
        "source": None,
        "text": None,
        "missing_from_cli": False,
        "cli_own_video_only": False,
        "txt_path": None,
        "srt_path": None,
    }
    xingtu_stats: dict[str, Any] = {}
    comments: list[dict[str, Any]] = []
    comment_replies: list[dict[str, Any]] = []
    comment_words: list[dict[str, Any]] = []
    media_download: dict[str, Any] = {"downloaded": False, "path": None, "probe": None, "play_url_found": False}

    # 1. Free CLI `video text` first when logged in (v1.0.12 only allows own videos;
    #    `video get` and `comment list` were removed in official v1.0.12)
    if cli_ready and resolved_id:
        engines_used.append("douyin-open-cli")
        text_resp = cli.run_readonly(["video", "text", "--video-id", resolved_id])
        cli_text, is_missing, own_only, text_reason = _extract_cli_text(text_resp)
        if cli_text:
            transcript["source"] = "douyin-open-cli (high_quality_text)"
            transcript["text"] = cli_text
        else:
            transcript["missing_from_cli"] = is_missing
            transcript["cli_own_video_only"] = own_only
            if text_reason:
                notes.append(text_reason)
    elif not cli_ready:
        notes.append("官方 douyin-open-cli 当前未登录，跳过免费自有视频文稿查询，直接走 BeatAPI 通道。")

    # 2. If share_url already fetched detail during resolve, reuse it without extra cost
    if target.get("share_detail_response"):
        aweme = engine.dig_aweme_detail(target["share_detail_response"])
        if aweme:
            video_info = {**video_info, **{k: v for k, v in engine.normalize_aweme(aweme).items() if v}}
            if "beatapi" not in engines_used:
                engines_used.append("beatapi")

    # 3. BeatAPI enrichment (real play count + detail fallback + missing-text download fallback)
    if api.configured and resolved_id and not budget_tripped:
        if "beatapi" not in engines_used:
            engines_used.append("beatapi")

        if not video_info.get("desc"):
            try:
                detail_resp = api.call("douyin.app.v3.fetch_one_video", {"aweme_id": resolved_id})
                aweme = engine.dig_aweme_detail(detail_resp)
                if aweme:
                    video_info = {**video_info, **{k: v for k, v in engine.normalize_aweme(aweme).items() if v}}
            except engine.BudgetLimitError as exc:
                budget_tripped = True
                notes.append(str(exc))
            except engine.EngineError as exc:
                notes.append(f"BeatAPI 作品详情拉取失败：{exc}")

        # Always enrich real play count & interact_rate (missing in official CLI)
        if not budget_tripped:
            try:
                play_resp = api.call("douyin.xingtu_v2.get_item_play_count", {"item_id": resolved_id})
                xingtu_stats = engine.extract_xingtu_stats(play_resp)
            except engine.BudgetLimitError as exc:
                budget_tripped = True
                notes.append(str(exc))
            except engine.EngineError as exc:
                notes.append(f"真实播放量接口暂不可用（部分小体量/新发作品未入星图库）：{exc}")

        if with_comments and not comments and not budget_tripped:
            try:
                cmt_resp = api.call("douyin.app.v3.fetch_video_comments", {"aweme_id": resolved_id, "cursor": 0, "count": 20})
                raw_cmts = (cmt_resp.get("data") or {}).get("comments") or []
                if isinstance(raw_cmts, list):
                    comments = [
                        {
                            "cid": str(c.get("cid") or ""),
                            "text": str(c.get("text") or "").strip(),
                            "digg_count": int(c.get("digg_count") or 0),
                            "reply_comment_total": int(c.get("reply_comment_total") or 0),
                            "user": (c.get("user") or {}).get("nickname") if isinstance(c.get("user"), dict) else None,
                        }
                        for c in raw_cmts[:15]
                        if isinstance(c, dict)
                    ]
            except engine.BudgetLimitError as exc:
                budget_tripped = True
                notes.append(str(exc))
            except engine.EngineError as exc:
                notes.append(f"评论拉取失败：{exc}")

        if reply_comment_id and not budget_tripped:
            try:
                rep_resp = api.call(
                    "douyin.app.v3.fetch_video_comment_replies",
                    {"item_id": resolved_id, "comment_id": str(reply_comment_id), "cursor": 0, "count": 20},
                )
                raw_reps = (rep_resp.get("data") or {}).get("comments") or []
                if isinstance(raw_reps, list):
                    comment_replies = [
                        {
                            "cid": str(c.get("cid") or ""),
                            "text": str(c.get("text") or "").strip(),
                            "digg_count": int(c.get("digg_count") or 0),
                            "user": (c.get("user") or {}).get("nickname") if isinstance(c.get("user"), dict) else None,
                        }
                        for c in raw_reps[:15]
                        if isinstance(c, dict)
                    ]
            except engine.BudgetLimitError as exc:
                budget_tripped = True
                notes.append(str(exc))
            except engine.EngineError as exc:
                notes.append(f"楼中楼回复拉取失败：{exc}")

        if with_comment_words and not budget_tripped:
            try:
                cw_resp = api.call("douyin.billboard.fetch_hot_comment_word_list", {"aweme_id": resolved_id})
                comment_words = _extract_comment_words(cw_resp)
            except engine.BudgetLimitError as exc:
                budget_tripped = True
                notes.append(str(exc))
            except engine.EngineError as exc:
                notes.append(f"评论热词词云拉取失败：{exc}")

        need_fallback_download = (not no_download) and (
            force_download
            or do_transcribe
            or (auto_fallback_download and bool(transcript["missing_from_cli"]))
        )
        if need_fallback_download and not budget_tripped:
            try:
                dl_params = {"aweme_id": resolved_id} if resolved_id else {"share_url": share_url}
                hq_resp = api.call("douyin.app.v3.fetch_video_high_quality_play_url", dl_params)
                hq_data = hq_resp.get("data") if isinstance(hq_resp.get("data"), dict) else {}
                play_url = hq_data.get("original_video_url") or hq_data.get("play_url")
                media_download["play_url_found"] = bool(play_url)
                media_download["file_size_in_mb"] = hq_data.get("file_size_in_mb")
                if play_url:
                    out_dir = Path(output_dir).expanduser().resolve() if output_dir else Path.cwd() / "output" / "breakdown"
                    saved = engine.download_file(str(play_url), out_dir / f"douyin_{resolved_id}")
                    media_download["downloaded"] = True
                    media_download["path"] = str(saved)
                    media_download["probe"] = engine.probe_video(saved)
                    if do_transcribe:
                        tr = engine.transcribe_video_local(saved, out_dir / f"douyin_{resolved_id}_transcript")
                        if tr.get("ok"):
                            transcript["source"] = "local-whisper-cli (fallback)"
                            transcript["text"] = tr.get("text")
                            transcript["txt_path"] = tr.get("txt_path")
                            transcript["srt_path"] = tr.get("srt_path")
                        else:
                            notes.append(f"本地转写未完成：{tr.get('reason')}")
            except engine.BudgetLimitError as exc:
                budget_tripped = True
                notes.append(str(exc))
            except engine.EngineError as exc:
                notes.append(f"无水印原片下载兜底失败：{exc}")
        elif not transcript["text"] and not budget_tripped:
            notes.append("当前未下载原片（省去 $0.015）；如需下载无水印原片并本地转写文案，请加 `--download --transcribe`。")
    elif not api.configured:
        notes.append(
            f"未配置 BeatAPI Key（免费降级模式）：官方 CLI v1.0.12 已移除公开作品详情/评论读取并限制文稿仅可查自己视频；如需拆解他人爆款、查真实播放量、读评论与楼中楼或无水印原片转写，请{engine.BEATAPI_BIND_HINT}"
        )
        if not resolved_id and share_url:
            notes.append("本地 302 跳转未能解析出数字 aweme_id；请传入包含 `/video/<数字ID>` 的完整链接、直接传 `--item-id`，或配置 BeatAPI Key（https://beatapi.io）。")

    # Merge best-known metrics (ensure numeric types even if API returns numeric strings)
    watch_cnt = engine.to_int(xingtu_stats.get("watch_cnt")) or engine.to_int(video_info.get("play_count"))
    digg_cnt = (
        engine.to_int(xingtu_stats.get("like_cnt"))
        if xingtu_stats.get("like_cnt") is not None
        else engine.to_int(video_info.get("digg_count"))
    )
    comment_cnt = (
        engine.to_int(xingtu_stats.get("comment_cnt"))
        if xingtu_stats.get("comment_cnt") is not None
        else engine.to_int(video_info.get("comment_count"))
    )
    collect_cnt = (
        engine.to_int(xingtu_stats.get("favorite_cnt"))
        if xingtu_stats.get("favorite_cnt") is not None
        else engine.to_int(video_info.get("collect_count"))
    )
    share_cnt = (
        engine.to_int(xingtu_stats.get("share_cnt"))
        if xingtu_stats.get("share_cnt") is not None
        else engine.to_int(video_info.get("share_count"))
    )
    interact_rate = engine.to_float(xingtu_stats.get("interact_rate"))

    like_to_play = (digg_cnt / watch_cnt) if (watch_cnt and digg_cnt is not None and watch_cnt > 0) else None
    collect_to_like = (collect_cnt / digg_cnt) if (digg_cnt and collect_cnt is not None and digg_cnt > 0) else None
    share_to_like = (share_cnt / digg_cnt) if (digg_cnt and share_cnt is not None and digg_cnt > 0) else None

    if not video_info.get("desc") and xingtu_stats.get("title"):
        video_info["desc"] = xingtu_stats["title"]
    if not video_info.get("aweme_id") and resolved_id:
        video_info["aweme_id"] = resolved_id
        video_info["url"] = f"https://www.douyin.com/video/{resolved_id}"

    status = "ok" if (resolved_id and (video_info.get("desc") or watch_cnt is not None or transcript["text"])) else "degraded"

    return {
        "status": status,
        "item_id": resolved_id,
        "share_url": share_url,
        "engines_used": engines_used,
        "cli_logged_in": cli_ready,
        "beatapi_configured": api.configured,
        "video": video_info,
        "metrics": {
            "watch_cnt": watch_cnt,
            "like_cnt": digg_cnt,
            "comment_cnt": comment_cnt,
            "favorite_cnt": collect_cnt,
            "share_cnt": share_cnt,
            "interact_rate": interact_rate,
            "like_to_play_ratio": round(like_to_play, 4) if like_to_play is not None else None,
            "collect_to_like_ratio": round(collect_to_like, 4) if collect_to_like is not None else None,
            "share_to_like_ratio": round(share_to_like, 4) if share_to_like is not None else None,
        },
        "transcript": transcript,
        "media_download": media_download,
        "top_comments": comments,
        "comment_replies": comment_replies,
        "comment_words": comment_words,
        "notes": notes,
        "cost": tracker.summary_dict(),
        "cost_summary": tracker.human_summary(),
    }


def render_human(res: dict[str, Any]) -> str:
    v = res["video"]
    m = res["metrics"]
    t = res["transcript"]
    lines = [
        f"# 单条爆款深度拆解 · {res.get('item_id') or '未解析 ID'}",
        "",
        f"- **引擎路由**：{', '.join(res['engines_used']) if res['engines_used'] else '无可用引擎（降级）'}",
        f"- **作品标题**：{v.get('desc') or '（未获取到标题）'}",
        f"- **作者**：{v.get('author_nickname') or '-'} | **时长**：{v.get('duration_sec') or '-'}s | **发布时间**：{v.get('create_time') or '-'}",
        f"- **作品链接**：{v.get('url') or res.get('share_url') or '-'}",
        "",
        "## 核心流量与互动账本",
        f"- 真实播放量：**{engine.format_count(m['watch_cnt'])}** | 互动率：**{engine.format_percent(m['interact_rate']) if m['interact_rate'] is not None else '-'}**",
        f"- 点赞：{engine.format_count(m['like_cnt'])} | 评论：{engine.format_count(m['comment_cnt'])} | 收藏：{engine.format_count(m['favorite_cnt'])} | 转发：{engine.format_count(m['share_cnt'])}",
        f"- 赞播比：{engine.format_percent(m['like_to_play_ratio'], is_ratio=True) if m['like_to_play_ratio'] is not None else '-'} | 藏赞比（干货度）：{engine.format_percent(m['collect_to_like_ratio'], is_ratio=True) if m['collect_to_like_ratio'] is not None else '-'} | 转赞比（传播度）：{engine.format_percent(m['share_to_like_ratio'], is_ratio=True) if m['share_to_like_ratio'] is not None else '-'}",
        "",
        "## 文稿与画面文本",
    ]
    if t.get("text"):
        preview = t["text"][:1200] + ("..." if len(t["text"]) > 1200 else "")
        lines.append(f"- 来源：{t['source']}")
        lines.append(f"\n{preview}")
    elif not res["media_download"].get("downloaded"):
        lines.append("- 当前未下载原片（省去 $0.015）；如需下载无水印原片并本地转写文案，请加 `--download --transcribe`。")
    else:
        lines.append("- 已下载原片但未启用本地转写；可加 `--transcribe` 调用本地 Whisper 出稿。")

    if res["media_download"].get("downloaded"):
        probe = res["media_download"].get("probe") or {}
        lines.append("")
        lines.append("## 无水印原片已落盘")
        lines.append(
            f"- 路径：`{res['media_download']['path']}` | 大小：{probe.get('size_mb', '-')} MB | 分辨率：{probe.get('width', '?')}x{probe.get('height', '?')} | 时长：{probe.get('duration_sec', '-')}s"
        )

    if res["top_comments"]:
        lines.append("")
        lines.append(f"## 高赞评论节选（{len(res['top_comments'])} 条）")
        for idx, c in enumerate(res["top_comments"][:8], start=1):
            cid_str = f" | cid=`{c['cid']}`" if c.get("cid") else ""
            lines.append(f"{idx}. [{engine.format_count(c['digg_count'])}赞{cid_str}] {c['text']}")

    if res.get("comment_replies"):
        lines.append("")
        lines.append(f"## 楼中楼回复节选（{len(res['comment_replies'])} 条）")
        for idx, c in enumerate(res["comment_replies"][:8], start=1):
            lines.append(f"{idx}. [{engine.format_count(c['digg_count'])}赞] {c['text']}")

    if res.get("comment_words"):
        lines.append("")
        words_str = " / ".join(w["word"] for w in res["comment_words"][:12])
        lines.append(f"## 评论区高频热词\n- {words_str}")

    if res["notes"]:
        lines.append("")
        lines.append("## 路由与降级说明")
        for note in res["notes"]:
            lines.append(f"- {note}")

    lines.append("")
    lines.append(f"> {res['cost_summary']}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="抖音单条爆款双引擎深度拆解")
    parser.add_argument("--input", help="抖音分享口令、短链或作品链接")
    parser.add_argument("--item-id", help="抖音作品数字 ID (aweme_id / item_id)")
    parser.add_argument("--no-download", action="store_true", help="显式禁止下载视频（默认已不自动下载）")
    parser.add_argument("--download", action="store_true", help="显式下载高清无水印原片（约 $0.015）")
    parser.add_argument(
        "--auto-fallback-download",
        action="store_true",
        help="仅在官方 CLI 返回 28001007 缺文稿时自动下载无水印原片兜底（约 $0.015）",
    )
    parser.add_argument("--transcribe", action="store_true", help="下载无水印原片后调用本地 ffmpeg + whisper-cli 自动转写")
    parser.add_argument("--comments", action="store_true", help="同步拉取高赞一级评论用于受众痛点分析（BeatAPI）")
    parser.add_argument("--reply-comment-id", help="可选：拉取指定一级评论 ID 下的楼中楼回复（BeatAPI）")
    parser.add_argument("--comment-words", action="store_true", help="可选：拉取作品评论区热词词云权重（BeatAPI）")
    parser.add_argument("--output-dir", help="视频与转写文稿保存目录")
    parser.add_argument("--max-usd", type=float, default=None, help="单次运行 BeatAPI 预算上限（美元，默认 0.20，0=不限）")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON")
    parser.add_argument("--no-beatapi", action="store_true", help="禁用 BeatAPI（强制免费 CLI 降级模式）")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if not args.input and not args.item_id:
        print("请提供 `--input <分享链接/口令>` 或 `--item-id <作品ID>`。", file=sys.stderr)
        return 2
    res = run_breakdown(
        raw_input=args.input,
        item_id=args.item_id,
        no_download=args.no_download,
        force_download=args.download,
        auto_fallback_download=args.auto_fallback_download,
        do_transcribe=args.transcribe,
        with_comments=args.comments,
        reply_comment_id=args.reply_comment_id,
        with_comment_words=args.comment_words,
        output_dir=args.output_dir,
        max_usd=args.max_usd,
        disable_beatapi=args.no_beatapi,
    )
    engine.print_output(res, render_human(res), args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
