#!/usr/bin/env python3
"""Workflow 5: Creator self-review, safe publish preflight, and comment anti-duplicate guard.

SAFETY INVARIANT:
- Never executes `video upload`, `video publish`, `comment create`, or `comment reply` with `--yes`.
- Always stops at preview / `publish.json` / comment draft so the human reviews and confirms explicitly.
- Strictly forbids bulk commenting or DM spamming.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
import shlex
import statistics
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine  # noqa: E402


CLI_UPLOAD_TIMEOUT_SEC = 120
SAFE_UPLOAD_THRESHOLD_SEC = 90
MAX_TITLE_LENGTH = 1000
MAX_COMMENT_LENGTH = 300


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
    data = resp.get("data") if isinstance(resp.get("data"), dict) else {}
    raw_list = data.get("List") or data.get("list") or data.get("VideoList") or data.get("aweme_list") or []
    videos = [engine.normalize_aweme(item) for item in raw_list if isinstance(item, dict)]

    notes: list[str] = []
    if with_play_stats and videos:
        if api.configured:
            ids = [v["aweme_id"] for v in videos[:20] if v.get("aweme_id")]
            if ids:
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
                        w = engine.to_int(st.get("watch_cnt")) if isinstance(st, dict) else None
                        if w is not None:
                            v["play_count"] = w
                            v["interact_rate"] = engine.to_float(st.get("interact_rate"))
                except engine.BudgetLimitError as exc:
                    notes.append(str(exc))
                except engine.EngineError as exc:
                    notes.append(f"商业播放量补全失败：{exc}")
        else:
            notes.append(
                f"未配置 BeatAPI Key：当前仅基于官方 CLI 免费接口统计点赞/评论/收藏，不含商业真实播放量；{engine.BEATAPI_BIND_HINT}"
            )

    diggs = [v["digg_count"] for v in videos]
    summary = {
        "sample_size": len(videos),
        "median_digg": int(statistics.median(diggs)) if diggs else 0,
        "avg_digg": round(sum(diggs) / len(diggs), 1) if diggs else 0,
        "max_digg": max(diggs) if diggs else 0,
    }
    return {
        "status": "ok",
        "summary": summary,
        "videos": videos[:20],
        "notes": notes,
        "cost": tracker.summary_dict(),
        "cost_summary": tracker.human_summary(),
    }


def run_preflight_publish(
    *,
    video_file: str,
    title: str,
    cover_file: str | None = None,
    cover_tsp: float | None = None,
    private_status: int = 1,
    upload_mbps: float = 10.0,
    out_path: str | None = None,
) -> dict[str, Any]:
    """Check media, estimate CLI 120s upload timeout, and build publish.json WITHOUT publishing."""
    vpath = Path(video_file).expanduser().resolve()
    probe = engine.probe_video(vpath)
    warnings: list[str] = []
    blockers: list[str] = []

    if not probe["exists"]:
        blockers.append(f"视频文件不存在：{vpath}")
    elif probe["ffprobe_available"] and not probe["valid_video"]:
        blockers.append("ffprobe 无法识别为有效视频文件，请检查编码或文件完整性。")

    clean_title = (title or "").strip()
    if not clean_title:
        blockers.append("投稿标题不能为空。")
    elif len(clean_title) > MAX_TITLE_LENGTH:
        blockers.append(f"标题字数 {len(clean_title)} 超过抖音上限 {MAX_TITLE_LENGTH} 字。")

    if cover_file:
        cpath = Path(cover_file).expanduser().resolve()
        if not cpath.is_file():
            blockers.append(f"自定义封面文件不存在：{cpath}")
        elif cpath.stat().st_size > 300 * 1024 * 1024:
            blockers.append("自定义封面超过 300 MiB 限制。")
        else:
            warnings.append(
                "自定义封面必须先执行 `douyin-open-cli video upload-image --file <封面> --yes` 拿到 `image_id`，再填入 `custom_cover_image_url`（不可直接填本地路径或普通 URL）。"
            )

    size_mb = float(probe.get("size_mb") or 0.0)
    mbps = max(upload_mbps, 0.5)
    estimated_upload_sec = round((size_mb * 8.0) / mbps, 1) if size_mb > 0 else 0.0
    upload_risk = "ok"
    compress_cmd = None
    if estimated_upload_sec >= CLI_UPLOAD_TIMEOUT_SEC:
        upload_risk = "high_timeout_risk"
        warnings.append(
            f"按上行 {mbps} Mbps 估算，上传约需 {estimated_upload_sec}s，极易触发官方 CLI ~120s 上传超时！强烈建议先压缩码率。"
        )
        compress_cmd = (
            f"ffmpeg -i {shlex.quote(str(vpath))} -c:v libx264 -crf 24 -preset medium "
            f"-c:a aac -b:a 128k -movflags +faststart {shlex.quote(str(vpath.with_stem(vpath.stem + '_compressed')))}"
        )
    elif estimated_upload_sec >= SAFE_UPLOAD_THRESHOLD_SEC:
        upload_risk = "medium_timeout_risk"
        warnings.append(f"估算上传耗时 {estimated_upload_sec}s，接近 120s 上限，建议在稳定高速网络下上传或适当压缩。")

    visibility_map = {0: "全部人可见（公开）", 1: "仅自己可见（安全默认）", 2: "仅好友可见"}
    publish_draft: dict[str, Any] = {
        "video_id": "<第一步 video upload 返回的加密 video_id>",
        "text": clean_title,
        "private_status": private_status,
        "publish_way": 0,
    }
    if cover_tsp is not None:
        publish_draft["cover_tsp"] = cover_tsp
    if cover_file:
        publish_draft["custom_cover_image_url"] = "<先用 video upload-image 上传封面后填入返回的 image_id>"

    saved_draft_path = None
    if out_path:
        dest = Path(out_path).expanduser().resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(publish_draft, ensure_ascii=False, indent=2), encoding="utf-8")
        saved_draft_path = str(dest)

    next_manual_commands = [
        f"douyin-open-cli video upload --file {shlex.quote(str(vpath))} --dry-run",
        f"# 人工核对无误后再手动执行上传：",
        f"douyin-open-cli video upload --file {shlex.quote(str(vpath))} --yes",
    ]
    if cover_file:
        next_manual_commands.append(
            f"douyin-open-cli video upload-image --file {shlex.quote(str(Path(cover_file).expanduser().resolve()))} --yes"
        )
    if saved_draft_path:
        next_manual_commands.append(
            f"# 将返回的 video_id（及封面 image_id）填入 {saved_draft_path} 后，人工确认再执行："
        )
        next_manual_commands.append(f"douyin-open-cli video publish --data @{shlex.quote(saved_draft_path)} --yes")
    else:
        next_manual_commands.append(
            f"douyin-open-cli video publish --video-id <UPLOADED_VIDEO_ID> --title {shlex.quote(clean_title)} --yes"
        )

    return {
        "status": "blocked" if blockers else "ready_for_human_confirmation",
        "executed_write": False,
        "safety_gate": "STOPPED_BEFORE_WRITE",
        "video_file": str(vpath),
        "probe": probe,
        "upload_estimate": {
            "assumed_upload_mbps": mbps,
            "estimated_seconds": estimated_upload_sec,
            "cli_timeout_seconds": CLI_UPLOAD_TIMEOUT_SEC,
            "risk": upload_risk,
            "suggested_compress_cmd": compress_cmd,
        },
        "visibility": visibility_map.get(private_status, str(private_status)),
        "publish_draft": publish_draft,
        "draft_file": saved_draft_path,
        "blockers": blockers,
        "warnings": warnings,
        "manual_commands_after_confirmation": next_manual_commands,
    }


def _load_guard_state(state_path: Path) -> dict[str, Any]:
    if state_path.is_file():
        try:
            data = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            pass
    return {"replied_targets": {}}


def run_comment_guard(
    *,
    video_id: str,
    draft_text: str,
    comment_id: str | None = None,
    state_file: str | None = None,
    disable_beatapi: bool = False,
    cli: engine.DouyinCLIClient | None = None,
    api: engine.BeatAPIClient | None = None,
) -> dict[str, Any]:
    """Single-comment anti-duplicate check & preview. Never posts automatically."""
    cli = cli or engine.DouyinCLIClient()
    tracker = api.tracker if api is not None else engine.CostTracker()
    api = api or engine.BeatAPIClient(tracker=tracker, disabled=disable_beatapi)

    clean_vid = engine.extract_item_id(video_id) or video_id.strip()
    clean_draft = (draft_text or "").strip()
    blockers: list[str] = []
    warnings: list[str] = []

    if not clean_vid or not clean_vid.isdigit():
        blockers.append(f"作品 ID 格式无效：{video_id}")
    if not clean_draft:
        blockers.append("拟发送的评论/回复内容不能为空。")
    elif len(clean_draft) > MAX_COMMENT_LENGTH:
        warnings.append(f"草稿长度 {len(clean_draft)} 字偏长，建议精简至 {MAX_COMMENT_LENGTH} 字以内提高可读性。")

    state_path = Path(state_file).expanduser().resolve() if state_file else Path.cwd() / "comment_guard_state.json"
    state = _load_guard_state(state_path)
    target_key = f"{clean_vid}:{comment_id or 'top_level'}"
    previous_record = (state.get("replied_targets") or {}).get(target_key)
    duplicate_detected = bool(previous_record)
    if duplicate_detected:
        blockers.append(
            f"本地防重账本显示该目标（{target_key}）已于 {previous_record.get('at')} 记录过回复，已拦截防重复回复。"
        )

    # Check live replies when CLI is logged in (read-only)
    live_check = "skipped"
    existing_replies_count = 0
    auth = cli.auth_status()
    if auth["installed"] and auth["logged_in"] and clean_vid.isdigit():
        if comment_id:
            resp = cli.run_readonly(
                ["comment", "reply-list", "--video-id", clean_vid, "--comment-id", comment_id, "--page-size", "20"]
            )
            replies = (resp.get("data") or {}).get("Comments") or (resp.get("data") or {}).get("comments") or []
            existing_replies_count = len(replies) if isinstance(replies, list) else 0
            live_check = "cli_reply_list_checked"
            for r in replies if isinstance(replies, list) else []:
                if isinstance(r, dict) and str(r.get("text") or r.get("Text") or "").strip() == clean_draft:
                    duplicate_detected = True
                    blockers.append("线上该评论下已存在完全相同的回复正文，已拦截防重发。")
                    break
        else:
            resp = cli.run_readonly(["comment", "list", "--video-id", clean_vid, "--page-size", "20"])
            cmts = (resp.get("data") or {}).get("Comments") or (resp.get("data") or {}).get("comments") or []
            existing_replies_count = len(cmts) if isinstance(cmts, list) else 0
            live_check = "cli_comment_list_checked"
    else:
        warnings.append("官方 CLI 当前未登录，仅完成本地防重账本校验；人工执行前请确认线上未重复回复。")

    if comment_id:
        manual_cmd = (
            f"douyin-open-cli comment reply --video-id {shlex.quote(clean_vid)} "
            f"--comment-id {shlex.quote(comment_id)} --text {shlex.quote(clean_draft)} --yes"
        )
    else:
        manual_cmd = (
            f"douyin-open-cli comment create --video-id {shlex.quote(clean_vid)} "
            f"--text {shlex.quote(clean_draft)} --yes"
        )

    return {
        "status": "blocked_duplicate_or_invalid" if blockers else "draft_ready_for_human_confirmation",
        "executed_write": False,
        "safety_gate": "STOPPED_BEFORE_WRITE",
        "policy": "本工具仅支持单条人工确认评论/回复，严格禁止批量刷评与私信骚扰。",
        "target": {"video_id": clean_vid, "comment_id": comment_id, "target_key": target_key},
        "draft_text": clean_draft,
        "duplicate_detected": duplicate_detected,
        "live_check": live_check,
        "existing_items_inspected": existing_replies_count,
        "blockers": blockers,
        "warnings": warnings,
        "manual_command_after_confirmation": None if blockers else manual_cmd,
        "timestamp": dt.datetime.now().isoformat(timespec="seconds"),
        "cost": tracker.summary_dict(),
        "cost_summary": tracker.human_summary(),
    }


def render_human(mode: str, res: dict[str, Any]) -> str:
    if mode == "review":
        if res["status"] != "ok":
            return f"# 个人作品复盘\n\n- 状态：{res['status']}\n- 说明：{res.get('message')}\n\n> {res['cost_summary']}"
        s = res["summary"]
        lines = [
            f"# 个人作品复盘（最近 {s['sample_size']} 条）",
            f"- 点赞中位数：**{engine.format_count(s['median_digg'])}** | 均值：{engine.format_count(s['avg_digg'])} | 最高：{engine.format_count(s['max_digg'])}",
            "",
        ]
        for idx, v in enumerate(res["videos"][:10], start=1):
            play = f" | 播放 {engine.format_count(v['play_count'])}" if v.get("play_count") else ""
            lines.append(
                f"{idx}. {v['desc'][:60] or '（无标题）'} — 点赞 {engine.format_count(v['digg_count'])}{play} (`{v['aweme_id']}`)"
            )
        for n in res.get("notes") or []:
            lines.append(f"- {n}")
        lines.append(f"\n> {res['cost_summary']}")
        return "\n".join(lines)

    if mode == "preflight-publish":
        p = res["probe"]
        est = res["upload_estimate"]
        lines = [
            "# 安全投稿预检（已停在发布前一步 · 未执行任何写入）",
            "",
            f"- **安全状态**：`{res['status']}`（`executed_write=False`）",
            f"- **本地视频**：`{res['video_file']}` | 大小 {p.get('size_mb', 0)} MB | 分辨率 {p.get('width', '?')}x{p.get('height', '?')} | 时长 {p.get('duration_sec', '-')}s",
            f"- **上传超时预估**：按 {est['assumed_upload_mbps']} Mbps 预计耗时 **{est['estimated_seconds']}s**（CLI 上限 ~{est['cli_timeout_seconds']}s，风险：`{est['risk']}`）",
            f"- **可见范围**：{res['visibility']}",
            f"- **拟用标题**：{res['publish_draft']['text']}",
        ]
        if res.get("draft_file"):
            lines.append(f"- **草稿文件**：`{res['draft_file']}`")
        if res["blockers"]:
            lines.append("\n## 阻断项（必须先修复）")
            for b in res["blockers"]:
                lines.append(f"- ❌ {b}")
        if res["warnings"]:
            lines.append("\n## 风险提示")
            for w in res["warnings"]:
                lines.append(f"- ⚠️ {w}")
        if est.get("suggested_compress_cmd"):
            lines.append(f"\n建议先压缩：\n```sh\n{est['suggested_compress_cmd']}\n```")
        lines.append("\n## 人工确认后手动执行命令")
        lines.append("```sh\n" + "\n".join(res["manual_commands_after_confirmation"]) + "\n```")
        return "\n".join(lines)

    # comment-guard
    lines = [
        "# 评论/回复防重检查与安全草稿（未执行发送）",
        "",
        f"- **安全状态**：`{res['status']}`（`executed_write=False`）",
        f"- **目标作品**：`{res['target']['video_id']}` | 回复一级评论：`{res['target']['comment_id'] or '无（一级评论）'}`",
        f"- **草稿正文**：{res['draft_text']}",
        f"- **防重检测**：{'⚠️ 命中重复/阻断' if res['duplicate_detected'] else '✅ 未检测到重复回复'}（线上检查：`{res['live_check']}`）",
        f"- **安全声明**：{res['policy']}",
    ]
    for b in res["blockers"]:
        lines.append(f"- ❌ {b}")
    for w in res["warnings"]:
        lines.append(f"- ⚠️ {w}")
    if res.get("manual_command_after_confirmation"):
        lines.append("\n## 人工核对无误后手动执行")
        lines.append(f"```sh\n{res['manual_command_after_confirmation']}\n```")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="个人复盘 + 安全投稿预检 + 评论防重回助手")
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p_rev = sub.add_parser("review", help="复盘自己最近发布的作品数据")
    p_rev.add_argument("--count", type=int, default=20)
    p_rev.add_argument("--with-play-stats", action="store_true", help="通过 BeatAPI 补全真实播放量")
    p_rev.add_argument("--max-usd", type=float, default=None, help="单次运行 BeatAPI 预算上限（美元，默认 0.20，0=不限）")
    p_rev.add_argument("--no-beatapi", action="store_true")
    p_rev.add_argument("--json", action="store_true")

    p_pub = sub.add_parser("preflight-publish", help="投稿前安检：校验视频、估算120s上传超时并生成 publish.json（不自动发布）")
    p_pub.add_argument("--file", required=True, help="本地视频文件路径")
    p_pub.add_argument("--title", required=True, help="拟发布标题与话题")
    p_pub.add_argument("--cover", help="可选自定义封面图路径")
    p_pub.add_argument("--cover-tsp", type=float, help="可选视频帧封面时间点（秒）")
    p_pub.add_argument("--private-status", type=int, choices=[0, 1, 2], default=1, help="0=公开, 1=仅自己可见(默认安全), 2=好友可见")
    p_pub.add_argument("--upload-mbps", type=float, default=10.0, help="当前网络上行带宽估算(Mbps，默认10)")
    p_pub.add_argument("--out", help="可选输出 publish.json 路径")
    p_pub.add_argument("--json", action="store_true")

    p_cmt = sub.add_parser("comment-guard", help="单条评论/回复防重检查与草稿预览（严禁自动发送与批量刷评）")
    p_cmt.add_argument("--video-id", required=True, help="目标作品 ID")
    p_cmt.add_argument("--draft", required=True, help="拟发送的评论或回复文本")
    p_cmt.add_argument("--comment-id", help="若为回复评论，填一级评论 ID")
    p_cmt.add_argument("--state-file", help="本地防重账本 JSON 路径")
    p_cmt.add_argument("--no-beatapi", action="store_true")
    p_cmt.add_argument("--json", action="store_true")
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
    elif args.subcommand == "preflight-publish":
        res = run_preflight_publish(
            video_file=args.file,
            title=args.title,
            cover_file=args.cover,
            cover_tsp=args.cover_tsp,
            private_status=args.private_status,
            upload_mbps=args.upload_mbps,
            out_path=args.out,
        )
    else:
        res = run_comment_guard(
            video_id=args.video_id,
            draft_text=args.draft,
            comment_id=args.comment_id,
            state_file=args.state_file,
            disable_beatapi=args.no_beatapi,
        )
    engine.print_output(res, render_human(args.subcommand, res), args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
