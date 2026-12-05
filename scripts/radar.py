#!/usr/bin/env python3
"""Workflow 3: Real viral radar & account-launch opportunity scanner."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine  # noqa: E402


BILLBOARD_ACTIONS: dict[str, tuple[str, str]] = {
    "low-fan": ("douyin.billboard.fetch_hot_total_low_fan_list", "低粉爆款榜（起号抄作业金矿）"),
    "high-play": ("douyin.billboard.fetch_hot_total_high_play_list", "高完播率榜"),
    "high-fan": ("douyin.billboard.fetch_hot_total_high_fan_list", "高涨粉率榜"),
}


def _normalize_billboard_items(resp: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    data = resp.get("data")
    objs: list[Any] = []
    if isinstance(data, dict):
        inner = data.get("data")
        if isinstance(inner, dict) and isinstance(inner.get("objs"), list):
            objs = inner["objs"]
        elif isinstance(data.get("objs"), list):
            objs = data["objs"]
    items: list[dict[str, Any]] = []
    for raw in objs[:limit]:
        if not isinstance(raw, dict):
            continue
        fans = int(raw.get("fans_cnt") or 0)
        plays = int(raw.get("play_cnt") or 0)
        burst_ratio = round(plays / max(fans, 1), 1) if plays > 0 else None
        items.append(
            {
                "item_id": str(raw.get("item_id") or ""),
                "item_title": str(raw.get("item_title") or "").strip(),
                "nick_name": str(raw.get("nick_name") or "").strip(),
                "fans_cnt": fans,
                "play_cnt": plays,
                "like_cnt": int(raw.get("like_cnt") or 0),
                "like_rate": raw.get("like_rate"),
                "follow_rate": raw.get("follow_rate"),
                "burst_to_fans_ratio": burst_ratio,
                "item_url": raw.get("item_url") or (f"https://www.douyin.com/video/{raw.get('item_id')}" if raw.get("item_id") else None),
            }
        )
    return items


def _extract_search_videos(resp: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    """Extract normalized video items from BeatAPI video search v1/v2 responses."""
    raw_candidates: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    def _walk(node: Any, depth: int = 0) -> None:
        if depth > 6 or len(raw_candidates) >= limit:
            return
        if isinstance(node, dict):
            if isinstance(node.get("aweme_info"), dict):
                aw = node["aweme_info"]
                aid = str(aw.get("aweme_id") or aw.get("item_id") or "")
                if aid and aid not in seen_ids:
                    seen_ids.add(aid)
                    raw_candidates.append(aw)
                    return
            if ("aweme_id" in node or "item_id" in node) and (
                "desc" in node or "statistics" in node or "author" in node
            ):
                aid = str(node.get("aweme_id") or node.get("item_id") or "")
                if aid and aid not in seen_ids:
                    seen_ids.add(aid)
                    raw_candidates.append(node)
                    return
            for key in ("business_data", "data", "aweme_list", "video_list", "items", "list", "objs"):
                if key in node:
                    _walk(node[key], depth + 1)
        elif isinstance(node, list):
            for child in node:
                if len(raw_candidates) >= limit:
                    break
                _walk(child, depth + 1)

    _walk(resp.get("data"))
    return [engine.normalize_aweme(item) for item in raw_candidates[:limit]]


def _extract_suggest_words(resp: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    """Extract normalized search suggest keywords from BeatAPI search suggest response."""
    data = resp.get("data")
    rows: list[Any] = []
    if isinstance(data, dict):
        for key in ("sug_list", "data", "words", "list", "items"):
            cand = data.get(key)
            if isinstance(cand, list) and cand:
                rows = cand
                break
        if not rows and isinstance(data.get("data"), dict):
            inner = data["data"]
            for key in ("sug_list", "words", "list", "items"):
                cand = inner.get(key)
                if isinstance(cand, list) and cand:
                    rows = cand
                    break
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in rows:
        if len(out) >= limit:
            break
        if isinstance(raw, str):
            word = raw.strip()
        elif isinstance(raw, dict):
            word = str(
                raw.get("content")
                or raw.get("word")
                or raw.get("keyword")
                or raw.get("text")
                or raw.get("query")
                or ""
            ).strip()
        else:
            continue
        if word and word not in seen:
            seen.add(word)
            out.append({"keyword": word})
    return out


def _normalize_hot_topics(resp: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    data = resp.get("data")
    rows = data.get("current") if isinstance(data, dict) else []
    if not isinstance(rows, list):
        return []
    out: list[dict[str, Any]] = []
    for raw in rows[:limit]:
        if not isinstance(raw, dict):
            continue
        out.append(
            {
                "rank": raw.get("rank"),
                "category": raw.get("category"),
                "topic_name": raw.get("topic_name"),
                "topic_index": raw.get("topic_index"),
                "vv": raw.get("vv"),
                "content_cnt": raw.get("content_cnt"),
            }
        )
    return out


def run_radar(
    *,
    mode: str = "low-fan",
    limit: int = 10,
    date_window: int = 24,
    keyword: str = "",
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

    engines_used: list[str] = []
    notes: list[str] = []
    sections: dict[str, Any] = {}
    budget_tripped = False

    modes_to_run = ["low-fan", "high-play", "hot-topic"] if mode == "all" else [mode]

    for m in modes_to_run:
        if budget_tripped:
            break
        if m in BILLBOARD_ACTIONS:
            action, title = BILLBOARD_ACTIONS[m]
            if not api.configured:
                notes.append(
                    f"「{title}」需要 BeatAPI 商业接口（约 $0.003/次）；请{engine.BEATAPI_BIND_HINT}"
                )
                continue
            if "beatapi" not in engines_used:
                engines_used.append("beatapi")
            params: dict[str, Any] = {
                "page": 1,
                "page_size": max(1, min(limit, 50)),
                "date_window": date_window,
            }
            if keyword:
                params["keyword"] = keyword
            try:
                resp = api.call(action, params)
                sections[m] = {"title": title, "items": _normalize_billboard_items(resp, limit)}
            except engine.BudgetLimitError as exc:
                budget_tripped = True
                notes.append(str(exc))
            except engine.EngineError as exc:
                notes.append(f"{title}拉取失败：{exc}")

        elif m == "hot-topic":
            if not api.configured:
                notes.append(f"「抖音实时热点指数榜」需要配置 BeatAPI Key（约 $0.003/次）：{engine.BEATAPI_BIND_HINT}")
                continue
            if "beatapi" not in engines_used:
                engines_used.append("beatapi")
            try:
                resp = api.call("douyin.index.fetch_current_hot_topic", {})
                sections["hot-topic"] = {
                    "title": "抖音实时热点指数榜",
                    "items": _normalize_hot_topics(resp, limit),
                }
            except engine.BudgetLimitError as exc:
                budget_tripped = True
                notes.append(str(exc))
            except engine.EngineError as exc:
                notes.append(f"抖音实时热点指数拉取失败：{exc}")

        elif m == "keyword":
            if not keyword:
                notes.append("`--mode keyword` 需要传入 `--keyword <搜索词>`。")
                continue
            if api.configured:
                if "beatapi" not in engines_used:
                    engines_used.append("beatapi")
                search_params = {
                    "keyword": keyword,
                    "cursor": 0,
                    "sort_type": "0",
                    "publish_time": "0",
                    "filter_duration": "0",
                    "content_type": "1",
                    "search_id": "",
                    "backtrace": "",
                }
                search_items: list[dict[str, Any]] = []
                search_source = ""
                for action_name, label in (
                    ("douyin.search.fetch_video_search_v1", "BeatAPI 全站视频搜索 V1"),
                    ("douyin.search.fetch_video_search_v2", "BeatAPI 全站视频搜索 V2"),
                ):
                    try:
                        s_resp = api.call(action_name, search_params)
                        parsed = _extract_search_videos(s_resp, limit)
                        if parsed:
                            search_items = parsed
                            search_source = label
                            break
                    except engine.BudgetLimitError as exc:
                        budget_tripped = True
                        notes.append(str(exc))
                        break
                    except engine.EngineError as exc:
                        notes.append(f"{label} 调用失败，尝试备用接口：{exc}")

                if search_items:
                    notes.append(f"官方 CLI v1.0.12 已下线 V3 搜索，已通过 {search_source} 完整接管全站视频搜索。")
                    sections["keyword"] = {
                        "title": f"全站视频关键词搜索 · {keyword}",
                        "items": search_items,
                    }
                elif not budget_tripped:
                    notes.append("全站视频搜索未返回有效视频，已降级尝试 BeatAPI 低粉爆款榜关键词筛选。")
                    try:
                        resp = api.call(
                            "douyin.billboard.fetch_hot_total_low_fan_list",
                            {"page": 1, "page_size": max(1, min(limit, 50)), "date_window": date_window, "keyword": keyword},
                        )
                        sections["keyword"] = {
                            "title": f"低粉爆款榜关键词筛选 · {keyword}",
                            "items": _normalize_billboard_items(resp, limit),
                        }
                    except engine.BudgetLimitError as exc:
                        budget_tripped = True
                        notes.append(str(exc))
                    except engine.EngineError as exc:
                        notes.append(f"低粉爆款榜关键词筛选失败：{exc}")
            else:
                notes.append(
                    f"抖音官方 CLI 已全面下线站内 V3 搜索（服务端返回 28001056），全站关键词搜视频由 BeatAPI 接管；请{engine.BEATAPI_BIND_HINT}"
                )

        elif m == "image-text":
            if not keyword:
                notes.append("`--mode image-text` 需要传入 `--keyword <搜索词>`。")
                continue
            if not api.configured:
                notes.append(
                    f"抖音官方 CLI 已下线站内图文搜索，全站图文搜索由 BeatAPI (`douyin.search.fetch_image_search_v3`) 接管；请{engine.BEATAPI_BIND_HINT}"
                )
                continue
            if "beatapi" not in engines_used:
                engines_used.append("beatapi")
            try:
                img_resp = api.call(
                    "douyin.search.fetch_image_search_v3",
                    {"keyword": keyword, "cursor": 0, "search_id": ""},
                )
                sections["image-text"] = {
                    "title": f"全站图文关键词搜索 · {keyword}",
                    "items": _extract_search_videos(img_resp, limit),
                }
            except engine.BudgetLimitError as exc:
                budget_tripped = True
                notes.append(str(exc))
            except engine.EngineError as exc:
                notes.append(f"全站图文搜索失败：{exc}")

        elif m == "suggest":
            if not keyword:
                notes.append("`--mode suggest` 需要传入 `--keyword <搜索词>`。")
                continue
            if not api.configured:
                notes.append(
                    f"抖音搜索下拉推荐词需要 BeatAPI (`douyin.search.fetch_search_suggest`)；请{engine.BEATAPI_BIND_HINT}"
                )
                continue
            if "beatapi" not in engines_used:
                engines_used.append("beatapi")
            try:
                sug_resp = api.call("douyin.search.fetch_search_suggest", {"keyword": keyword})
                sections["suggest"] = {
                    "title": f"抖音搜索下拉推荐长尾词 · {keyword}",
                    "items": _extract_suggest_words(sug_resp, limit),
                }
            except engine.BudgetLimitError as exc:
                budget_tripped = True
                notes.append(str(exc))
            except engine.EngineError as exc:
                notes.append(f"抖音搜索下拉推荐词拉取失败：{exc}")

    status = "ok" if sections else "degraded"
    return {
        "status": status,
        "mode": mode,
        "date_window_hours": date_window,
        "keyword": keyword or None,
        "engines_used": engines_used,
        "beatapi_configured": api.configured,
        "sections": sections,
        "notes": notes,
        "cost": tracker.summary_dict(),
        "cost_summary": tracker.human_summary(),
    }


def render_human(res: dict[str, Any]) -> str:
    lines = [
        f"# 抖音真热点与起号雷达 · mode={res['mode']}",
        "",
        f"- **引擎路由**：{', '.join(res['engines_used']) if res['engines_used'] else '无可用引擎（降级）'} | 时间窗口：{res['date_window_hours']}h"
        + (f" | 关键词：{res['keyword']}" if res.get("keyword") else ""),
    ]

    for key, sec in res["sections"].items():
        lines.append("")
        lines.append(f"## {sec['title']}（{len(sec['items'])} 条）")
        if key == "hot-topic":
            for item in sec["items"]:
                lines.append(
                    f"- #{item.get('rank')} **[{item.get('category') or '综合'}] {item.get('topic_name')}** — 指数 {engine.format_count(item.get('topic_index'))} | 播放 {engine.format_count(item.get('vv'))} | 内容数 {engine.format_count(item.get('content_cnt'))}"
                )
        elif key == "suggest":
            for idx, item in enumerate(sec["items"], start=1):
                lines.append(f"{idx}. {item.get('keyword')}")
        elif key in {"keyword", "image-text"} and sec["items"] and "desc" in sec["items"][0]:
            for idx, item in enumerate(sec["items"], start=1):
                lines.append(
                    f"{idx}. **{item['desc'][:70] or '（无标题）'}** — @{item['author_nickname'] or '-'} | 点赞 {engine.format_count(item['digg_count'])} | 评论 {engine.format_count(item.get('comment_count'))} | 收藏 {engine.format_count(item.get('collect_count'))} (`{item['aweme_id']}`)"
                )
        else:
            for idx, item in enumerate(sec["items"], start=1):
                ratio = f" | 爆粉比 **{item['burst_to_fans_ratio']}x**" if item.get("burst_to_fans_ratio") else ""
                lines.append(
                    f"{idx}. **{item['item_title'][:70] or '（无标题）'}** — @{item['nick_name'] or '-'}（粉丝 {engine.format_count(item['fans_cnt'])}）| 播放 **{engine.format_count(item['play_cnt'])}** | 点赞 {engine.format_count(item['like_cnt'])}{ratio} (`{item['item_id']}`)"
                )

    if res["notes"]:
        lines.append("")
        lines.append("## 说明与提示")
        for note in res["notes"]:
            lines.append(f"- {note}")

    lines.append("")
    lines.append(f"> {res['cost_summary']}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="抖音低粉爆款榜 / 高完播率榜 / 高涨粉率榜 / 实时指数 / 全站视频与图文搜索雷达")
    parser.add_argument(
        "--mode",
        choices=["low-fan", "high-play", "high-fan", "hot-topic", "keyword", "image-text", "suggest", "all"],
        default="low-fan",
        help="雷达模式（默认 low-fan；keyword=全站搜视频，image-text=全站搜图文，suggest=下拉推荐长尾词）",
    )
    parser.add_argument("--limit", type=int, default=10, help="每类返回条数（默认 10）")
    parser.add_argument("--date-window", type=int, choices=[1, 24, 72, 168], default=24, help="榜单时间窗口小时数（1/24/72/168）")
    parser.add_argument("--keyword", default="", help="过滤或搜索关键词")
    parser.add_argument("--max-usd", type=float, default=None, help="单次运行 BeatAPI 预算上限（美元，默认 0.20，0=不限）")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON")
    parser.add_argument("--no-beatapi", action="store_true", help="禁用 BeatAPI（模拟免费 CLI 降级模式）")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    res = run_radar(
        mode=args.mode,
        limit=args.limit,
        date_window=args.date_window,
        keyword=args.keyword,
        max_usd=args.max_usd,
        disable_beatapi=args.no_beatapi,
    )
    engine.print_output(res, render_human(res), args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
