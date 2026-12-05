#!/usr/bin/env python3
"""Workflow 5: Creator self-review, favorites importer, and local pre-publish QA.

Official `douyin-open-cli` v1.0.10–1.0.12 removed write commands (`video upload`,
`video publish`, `comment create/reply`, `avatar`). This module focuses on:
- `review`: Free personal published-video review via CLI `video list` (+ optional BeatAPI real play stats)
- `favorites`: Free personal Douyin favorites importer via CLI `user favorites` (+ optional BeatAPI play stats)
- `preflight-publish`: 100% offline ffprobe QA before manual upload on creator.douyin.com
"""

from __future__ import annotations

import argparse
from pathlib import Path
import shlex
import statistics
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine  # noqa: E402


MAX_TITLE_LENGTH = 1000
MAX_RECOMMENDED_SIZE_MB = 500.0
CREATOR_PORTAL_URL = "https://creator.douyin.com/"


def _enrich_videos_with_play_stats(
    videos: list[dict[str, Any]],
    *,
    api: engine.BeatAPIClient,
    notes: list[str],
) -> None:
    if not videos:
        return
    if not api.configured:
        notes.append(
            f"未配置 BeatAPI Key：当前仅返回官方 CLI 免费基础列表，不含真实播放量与互动率；{engine.BEATAPI_BIND_HINT}"
        )
        return
    ids = [v["aweme_id"] for v in videos[:20] if v.get("aweme_id")]
    if not ids:
        return
    try:
        st_resp = api.call("douyin.xingtu_v2.multi_get_item_stats", {"item_ids": ids})
        st_data = st_resp.get("data") if isinstance(st_resp.get("data"), dict) else {}
        items = st_data.get("items") or st_data.get("item_list") or []
        by_id = {
            str(x.get("item_id") or x.get("aweme_id") or ""): (x.get("stats") or x)
            for x in items
            if isinstance(x, dict)
        }
        for v in videos:
            st = by_id.get(v["aweme_id"])
            if not isinstance(st, dict):
                continue
            w = engine.to_int(st.get("watch_cnt"))
            if w is not None:
                v["play_count"] = w
            like = engine.to_int(st.get("like_cnt"))
            if like is not None and v.get("digg_count", 0) == 0:
                v["digg_count"] = like
            cmt = engine.to_int(st.get("comment_cnt"))
            if cmt is not None and v.get("comment_count", 0) == 0:
                v["comment_count"] = cmt
            fav = engine.to_int(st.get("favorite_cnt"))
            if fav is not None and v.get("collect_count", 0) == 0:
                v["collect_count"] = fav
            share = engine.to_int(st.get("share_cnt"))
            if share is not None and v.get("share_count", 0) == 0:
                v["share_count"] = share
            ir = engine.to_float(st.get("interact_rate"))
            if ir is not None:
                v["interact_rate"] = ir
    except engine.BudgetLimitError as exc:
        notes.append(str(exc))
    except engine.EngineError as exc:
        notes.append(f"商业播放量补全失败：{exc}")


def run_review(
    *,
    count: int = 20,
    with_play_stats: bool = False,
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

    auth = cli.auth_status()
    if not (auth["installed"] and auth["logged_in"]):
        return {
            "status": "degraded",
            "message": "个人作品复盘需要官方 `douyin-open-cli` 登录态；请先运行 `douyin-open-cli auth login` 扫码授权。",
            "videos": [],
            "cost": tracker.summary_dict(),
            "cost_summary": tracker.human_summary(),
        }

    resp = cli.run_readonly(["video", "list", "--count", str(max(1, min(count, 30)))])
    videos, item_ids = engine.extract_cli_video_items(resp)

    notes: list[str] = []
    if with_play_stats and videos:
        _enrich_videos_with_play_stats(videos, api=api, notes=notes)

    diggs = [v["digg_count"] for v in videos]
    plays = [v["play_count"] for v in videos if v.get("play_count")]
    summary = {
        "sample_size": len(videos),
        "item_ids_count": len(item_ids),
        "median_digg": int(statistics.median(diggs)) if diggs else 0,
        "avg_digg": round(sum(diggs) / len(diggs), 1) if diggs else 0,
        "max_digg": max(diggs) if diggs else 0,
        "median_play": int(statistics.median(plays)) if plays else None,
        "max_play": max(plays) if plays else None,
    }
    return {
        "status": "ok",
        "summary": summary,
        "videos": videos[:30],
        "notes": notes,
        "cost": tracker.summary_dict(),
        "cost_summary": tracker.human_summary(),
    }


def run_favorites(
    *,
    count: int = 20,
    with_play_stats: bool = False,
    max_usd: float | None = None,
    disable_beatapi: bool = False,
    cli: engine.DouyinCLIClient | None = None,
    api: engine.BeatAPIClient | None = None,
) -> dict[str, Any]:
    """Import user's Douyin favorites via free CLI `user favorites` into a breakdown queue."""
    cli = cli or engine.DouyinCLIClient()
    tracker = api.tracker if api is not None else engine.CostTracker(max_usd=max_usd)
    if api is not None and max_usd is not None:
        tracker.max_usd = engine.resolve_max_usd(max_usd)
    api = api or engine.BeatAPIClient(tracker=tracker, max_usd=max_usd, disabled=disable_beatapi)

    auth = cli.auth_status()
    if not (auth["installed"] and auth["logged_in"]):
        return {
            "status": "degraded",
            "message": "导出个人抖音收藏夹需要官方 `douyin-open-cli` 登录态；请先运行 `douyin-open-cli auth login` 扫码授权。",
            "videos": [],
            "cost": tracker.summary_dict(),
            "cost_summary": tracker.human_summary(),
        }

    resp = cli.run_readonly(["user", "favorites", "--count", str(max(1, min(count, 30)))])
    videos, item_ids = engine.extract_cli_video_items(resp)

    notes: list[str] = [
        "提示：官方 CLI v1.0.12 已限制 `video text` 仅可查自己视频；如需对收藏夹里的他人爆款做深度拆解（真实播放量/评论/无水印原片转写），可将下方任意 `item_id` 传入 `breakdown.py --item-id <ID> --comments`。"
    ]
    if with_play_stats and videos:
        _enrich_videos_with_play_stats(videos, api=api, notes=notes)

    for v in videos:
        if v.get("aweme_id"):
            v["breakdown_cmd"] = f'python3 "$SKILL_DIR/scripts/breakdown.py" --item-id {v["aweme_id"]} --comments'

    return {
        "status": "ok",
        "count": len(videos),
        "item_ids_count": len(item_ids),
        "videos": videos[:30],
        "notes": notes,
        "cost": tracker.summary_dict(),
        "cost_summary": tracker.human_summary(),
    }


def run_preflight_publish(
    *,
    video_file: str,
    title: str,
    cover_file: str | None = None,
) -> dict[str, Any]:
    """Offline local media QA before publishing manually on creator.douyin.com."""
    vpath = Path(video_file).expanduser().resolve()
    probe = engine.probe_video(vpath)
    warnings: list[str] = [
        f"抖音官方 CLI v1.0.10–1.0.12 已全面下线自动上传与投稿接口（video upload / publish）；本命令提供 100% 离线成片质检，质检通过后请前往抖音创作者服务平台（{CREATOR_PORTAL_URL}）或抖音 App 手动发布。"
    ]
    blockers: list[str] = []

    if not probe["exists"]:
        blockers.append(f"视频文件不存在：{vpath}")
    elif probe["ffprobe_available"] and not probe["valid_video"]:
        blockers.append("ffprobe 无法识别为有效视频文件，请检查编码或文件完整性。")

    clean_title = (title or "").strip()
    if not clean_title:
        blockers.append("拟发布标题不能为空。")
    elif len(clean_title) > MAX_TITLE_LENGTH:
        blockers.append(f"标题字数 {len(clean_title)} 超过抖音上限 {MAX_TITLE_LENGTH} 字。")

    if cover_file:
        cpath = Path(cover_file).expanduser().resolve()
        if not cpath.is_file():
            blockers.append(f"自定义封面文件不存在：{cpath}")
        elif cpath.stat().st_size > 20 * 1024 * 1024:
            warnings.append("自定义封面超过 20 MB，建议压缩至 5 MB 以内以加快创作者平台上传。")

    size_mb = float(probe.get("size_mb") or 0.0)
    compress_cmd = None
    if size_mb > MAX_RECOMMENDED_SIZE_MB:
        warnings.append(f"视频体积 {size_mb} MB 较大，建议发布前适当压缩以提升上传与转码速度。")
        compress_cmd = (
            f"ffmpeg -i {shlex.quote(str(vpath))} -c:v libx264 -crf 22 -preset medium "
            f"-c:a aac -b:a 128k -movflags +faststart {shlex.quote(str(vpath.with_stem(vpath.stem + '_compressed')))}"
        )

    if probe.get("video_codec") and probe["video_codec"] not in {"h264", "hevc"}:
        warnings.append(f"当前视频编码为 `{probe['video_codec']}`，建议转为 H.264 (`libx264`) 以确保全端兼容。")

    return {
        "status": "blocked" if blockers else "qa_passed_for_manual_upload",
        "executed_write": False,
        "publish_portal": CREATOR_PORTAL_URL,
        "video_file": str(vpath),
        "title": clean_title,
        "title_length": len(clean_title),
        "probe": probe,
        "suggested_compress_cmd": compress_cmd,
        "blockers": blockers,
        "warnings": warnings,
    }


def render_human(mode: str, res: dict[str, Any]) -> str:
    if mode == "review":
        if res["status"] != "ok":
            return f"# 个人作品复盘\n\n- 状态：{res['status']}\n- 说明：{res.get('message')}\n\n> {res['cost_summary']}"
        s = res["summary"]
        play_line = (
            f" | 播放中位数：**{engine.format_count(s['median_play'])}**（最高 {engine.format_count(s['max_play'])}）"
            if s.get("median_play") is not None
            else ""
        )
        lines = [
            f"# 个人作品复盘（最近 {s['sample_size']} 条）",
            f"- 点赞中位数：**{engine.format_count(s['median_digg'])}** | 均值：{engine.format_count(s['avg_digg'])} | 最高：{engine.format_count(s['max_digg'])}{play_line}",
            "",
        ]
        for idx, v in enumerate(res["videos"][:15], start=1):
            play = f" | 播放 {engine.format_count(v['play_count'])}" if v.get("play_count") else ""
            digg = f" | 点赞 {engine.format_count(v['digg_count'])}" if v.get("digg_count") else ""
            lines.append(f"{idx}. {v['desc'][:65] or '（无标题）'}{digg}{play} (`{v['aweme_id']}`)")
        for n in res.get("notes") or []:
            lines.append(f"- {n}")
        lines.append(f"\n> {res['cost_summary']}")
        return "\n".join(lines)

    if mode == "favorites":
        if res["status"] != "ok":
            return f"# 个人抖音收藏夹导入\n\n- 状态：{res['status']}\n- 说明：{res.get('message')}\n\n> {res['cost_summary']}"
        lines = [
            f"# 个人抖音收藏夹爆款清单（最近 {res['count']} 条）",
            "",
        ]
        for idx, v in enumerate(res["videos"][:20], start=1):
            play = f" | 播放 **{engine.format_count(v['play_count'])}**" if v.get("play_count") else ""
            like = f" | 点赞 {engine.format_count(v['digg_count'])}" if v.get("digg_count") else ""
            lines.append(
                f"{idx}. **{v['desc'][:70] or '（无标题）'}**{play}{like} (`{v['aweme_id']}`)"
            )
        if res.get("notes"):
            lines.append("")
            for n in res["notes"]:
                lines.append(f"- {n}")
        lines.append(f"\n> {res['cost_summary']}")
        return "\n".join(lines)

    # preflight-publish (local QA)
    p = res["probe"]
    lines = [
        "# 本地成片发布前质检（100% 离线 · 不执行自动投稿）",
        "",
        f"- **质检结果**：`{res['status']}`",
        f"- **本地视频**：`{res['video_file']}` | 大小 {p.get('size_mb', 0)} MB | 分辨率 {p.get('width', '?')}x{p.get('height', '?')} | 时长 {p.get('duration_sec', '-')}s | 编码 {p.get('video_codec', '-')}",
        f"- **拟用标题**（{res['title_length']} 字）：{res['title']}",
        f"- **推荐发布入口**：{res['publish_portal']}",
    ]
    if res["blockers"]:
        lines.append("\n## 阻断项（必须先修复）")
        for b in res["blockers"]:
            lines.append(f"- ❌ {b}")
    if res["warnings"]:
        lines.append("\n## 说明与建议")
        for w in res["warnings"]:
            lines.append(f"- ⚠️ {w}")
    if res.get("suggested_compress_cmd"):
        lines.append(f"\n建议先压缩：\n```sh\n{res['suggested_compress_cmd']}\n```")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="个人作品复盘 + 抖音收藏夹爆款导入 + 本地成片发布前质检")
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p_rev = sub.add_parser("review", help="复盘自己最近发布的作品数据（免费 CLI + 可选 BeatAPI 真实播放量）")
    p_rev.add_argument("--count", type=int, default=20)
    p_rev.add_argument("--with-play-stats", action="store_true", help="通过 BeatAPI 批量补全真实播放量与互动率")
    p_rev.add_argument("--max-usd", type=float, default=None, help="单次运行 BeatAPI 预算上限（美元，默认 0.20，0=不限）")
    p_rev.add_argument("--no-beatapi", action="store_true")
    p_rev.add_argument("--json", action="store_true")

    p_fav = sub.add_parser("favorites", help="免费导出自己抖音收藏夹里的爆款清单，直接送入拆解队列")
    p_fav.add_argument("--count", type=int, default=20)
    p_fav.add_argument("--with-play-stats", action="store_true", help="可选：通过 BeatAPI 批量补全收藏视频的真实播放量与互动率")
    p_fav.add_argument("--max-usd", type=float, default=None, help="单次运行 BeatAPI 预算上限（美元，默认 0.20，0=不限）")
    p_fav.add_argument("--no-beatapi", action="store_true")
    p_fav.add_argument("--json", action="store_true")

    p_pub = sub.add_parser("preflight-publish", help="纯本地成片发布前质检（ffprobe 编码/时长/分辨率/标题字数检查）")
    p_pub.add_argument("--file", required=True, help="本地视频文件路径")
    p_pub.add_argument("--title", required=True, help="拟发布标题与话题")
    p_pub.add_argument("--cover", help="可选自定义封面图路径")
    p_pub.add_argument("--json", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.subcommand == "review":
        res = run_review(
            count=args.count,
            with_play_stats=args.with_play_stats,
            max_usd=args.max_usd,
            disable_beatapi=args.no_beatapi,
        )
    elif args.subcommand == "favorites":
        res = run_favorites(
            count=args.count,
            with_play_stats=args.with_play_stats,
            max_usd=args.max_usd,
            disable_beatapi=args.no_beatapi,
        )
    else:
        res = run_preflight_publish(
            video_file=args.file,
            title=args.title,
            cover_file=args.cover,
        )
    engine.print_output(res, render_human(args.subcommand, res), args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
