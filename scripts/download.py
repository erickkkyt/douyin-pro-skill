#!/usr/bin/env python3
"""Workflow 4: Watermark-free HD video & metadata downloader (with ffprobe check)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine  # noqa: E402


def run_download(
    *,
    raw_input: str | None = None,
    item_ids: list[str] | None = None,
    output_dir: str | None = None,
    metadata_only: bool = False,
    do_transcribe: bool = False,
    max_usd: float | None = None,
    disable_beatapi: bool = False,
    api: engine.BeatAPIClient | None = None,
) -> dict[str, Any]:
    tracker = api.tracker if api is not None else engine.CostTracker(max_usd=max_usd)
    if api is not None and max_usd is not None:
        tracker.max_usd = engine.resolve_max_usd(max_usd)
    api = api or engine.BeatAPIClient(tracker=tracker, max_usd=max_usd, disabled=disable_beatapi)

    notes: list[str] = []
    targets: list[dict[str, str | None]] = []
    if item_ids:
        for raw_id in item_ids:
            cleaned = engine.extract_item_id(raw_id) or raw_id.strip()
            if cleaned:
                targets.append({"aweme_id": cleaned, "share_url": None})
    if raw_input:
        aid = engine.extract_item_id(raw_input)
        url = engine.extract_url(raw_input)
        if not aid and url:
            local_res = engine.resolve_short_url_local(url)
            if local_res.get("item_id"):
                aid = str(local_res["item_id"])
                notes.append("已通过本地 302 跳转 0 成本解析出作品 ID。")
        if aid or url:
            targets.append({"aweme_id": aid, "share_url": url})

    if not targets:
        return {
            "status": "error",
            "message": "未识别到有效的抖音作品 ID 或分享链接。",
            "items": [],
            "notes": notes,
            "cost": tracker.summary_dict(),
            "cost_summary": tracker.human_summary(),
        }

    if not api.configured:
        return {
            "status": "degraded",
            "beatapi_configured": False,
            "message": (
                "官方 douyin-open-cli 不提供无水印视频文件下载能力（单条高清无水印原片解析约 $0.015）。"
                f"请{engine.BEATAPI_BIND_HINT}"
            ),
            "items": [],
            "notes": notes,
            "cost": tracker.summary_dict(),
            "cost_summary": tracker.human_summary(),
        }

    out_dir = Path(output_dir).expanduser().resolve() if output_dir else Path.cwd() / "output" / "downloads"
    out_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []

    for idx, tgt in enumerate(targets, start=1):
        params: dict[str, Any] = {}
        if tgt["aweme_id"]:
            params["aweme_id"] = tgt["aweme_id"]
        elif tgt["share_url"]:
            params["share_url"] = tgt["share_url"]

        entry: dict[str, Any] = {
            "aweme_id": tgt["aweme_id"],
            "share_url": tgt["share_url"],
            "status": "pending",
        }
        try:
            resp = api.call("douyin.app.v3.fetch_video_high_quality_play_url", params)
            data = resp.get("data") if isinstance(resp.get("data"), dict) else {}
            play_url = data.get("original_video_url") or data.get("play_url")
            aweme_id = str(data.get("aweme_id") or tgt["aweme_id"] or f"item_{idx}")
            entry["aweme_id"] = aweme_id
            entry["file_size_in_mb"] = data.get("file_size_in_mb")
            entry["play_url_found"] = bool(play_url)

            meta_path = out_dir / f"douyin_{aweme_id}.meta.json"
            meta_payload = {
                "aweme_id": aweme_id,
                "share_url": tgt["share_url"],
                "file_size_in_mb": data.get("file_size_in_mb"),
                "request_id": resp.get("request_id"),
                "usage": resp.get("usage"),
            }
            meta_path.write_text(json.dumps(meta_payload, ensure_ascii=False, indent=2), encoding="utf-8")
            entry["meta_path"] = str(meta_path)

            if metadata_only:
                entry["status"] = "metadata_only"
                entry["original_video_url"] = play_url
            elif play_url:
                saved = engine.download_file(str(play_url), out_dir / f"douyin_{aweme_id}")
                probe = engine.probe_video(saved)
                entry["status"] = "downloaded" if (probe["valid_video"] or not probe["ffprobe_available"]) else "probe_warning"
                entry["video_path"] = str(saved)
                entry["probe"] = probe
                if do_transcribe and saved.is_file():
                    tr = engine.transcribe_video_local(saved, out_dir / f"douyin_{aweme_id}_transcript")
                    entry["transcript"] = tr
            else:
                entry["status"] = "no_play_url"
                entry["error"] = "接口未返回可用的无水印原片地址"
        except engine.BudgetLimitError as exc:
            entry["status"] = "budget_stopped"
            entry["error"] = str(exc)
            results.append(entry)
            notes.append(str(exc))
            break
        except engine.EngineError as exc:
            entry["status"] = "failed"
            entry["error"] = str(exc)
        results.append(entry)

    ok_count = sum(1 for r in results if r["status"] in {"downloaded", "metadata_only"})
    return {
        "status": "ok" if ok_count > 0 else "failed",
        "beatapi_configured": True,
        "output_dir": str(out_dir),
        "total": len(targets),
        "succeeded": ok_count,
        "items": results,
        "notes": notes,
        "cost": tracker.summary_dict(),
        "cost_summary": tracker.human_summary(),
    }


def render_human(res: dict[str, Any]) -> str:
    if res.get("status") in {"degraded", "error"}:
        return f"# 无水印高清原片下载\n\n- 状态：{res.get('status')}\n- 说明：{res.get('message')}\n\n> {res['cost_summary']}"

    lines = [
        f"# 无水印高清原片下载 · 成功 {res['succeeded']}/{res['total']}",
        f"- 保存目录：`{res['output_dir']}`",
        "",
    ]
    for idx, item in enumerate(res["items"], start=1):
        if item["status"] == "downloaded":
            p = item.get("probe") or {}
            lines.append(
                f"{idx}. ✅ `{item['aweme_id']}` → `{item['video_path']}` ({p.get('size_mb', item.get('file_size_in_mb', '-'))} MB, {p.get('width', '?')}x{p.get('height', '?')}, {p.get('duration_sec', '-')}s)"
            )
            tr = item.get("transcript")
            if isinstance(tr, dict) and tr.get("ok"):
                lines.append(f"   - 转写文稿：`{tr.get('txt_path')}`")
        elif item["status"] == "metadata_only":
            lines.append(f"{idx}. ℹ️ `{item['aweme_id']}` 仅保存元数据 → `{item['meta_path']}` (约 {item.get('file_size_in_mb', '-')} MB)")
        else:
            lines.append(f"{idx}. ❌ `{item.get('aweme_id') or '-'}` 失败：{item.get('error') or item['status']}")

    if res.get("notes"):
        lines.append("")
        lines.append("## 说明与提示")
        for note in res["notes"]:
            lines.append(f"- {note}")

    lines.append("")
    lines.append(f"> {res['cost_summary']}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="抖音高清无水印原片与元数据下载器（带 ffprobe 校验）")
    parser.add_argument("--input", help="单条抖音分享口令、短链或作品链接")
    parser.add_argument("--item-ids", help="多个作品 ID，逗号分隔")
    parser.add_argument("--output-dir", help="下载输出目录（默认 ./output/downloads）")
    parser.add_argument("--metadata-only", action="store_true", help="仅获取原片信息与元数据，不落盘视频文件")
    parser.add_argument("--transcribe", action="store_true", help="下载后调用本地 ffmpeg + whisper-cli 自动转写")
    parser.add_argument("--max-usd", type=float, default=None, help="单次运行 BeatAPI 预算上限（美元，默认 0.20，0=不限）")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON")
    parser.add_argument("--no-beatapi", action="store_true", help="禁用 BeatAPI（模拟无 Key 降级）")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    ids = [x.strip() for x in (args.item_ids or "").split(",") if x.strip()]
    if not args.input and not ids:
        print("请提供 `--input <分享链接/ID>` 或 `--item-ids <id1,id2>`。", file=sys.stderr)
        return 2
    res = run_download(
        raw_input=args.input,
        item_ids=ids,
        output_dir=args.output_dir,
        metadata_only=args.metadata_only,
        do_transcribe=args.transcribe,
        max_usd=args.max_usd,
        disable_beatapi=args.no_beatapi,
    )
    engine.print_output(res, render_human(res), args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
