#!/usr/bin/env python3
"""Workflow 2: Competitor account commercial-grade breakdown (dual-engine)."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import statistics
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine  # noqa: E402


PORTRAIT_OPTIONS: dict[int, str] = {
    1: "手机价格分布",
    2: "性别分布",
    3: "年龄分布",
    4: "省份分布",
    5: "城市分布",
    6: "城市线级分布",
    7: "手机品牌分布",
    8: "兴趣标签占比",
}


def _normalize_user_candidate(raw: dict[str, Any], source: str) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    u = raw.get("user_info") if isinstance(raw.get("user_info"), dict) else raw
    if not isinstance(u, dict):
        return None
    sec = str(u.get("sec_uid") or u.get("sec_user_id") or u.get("user_id") or "").strip()
    if not sec:
        return None
    return {
        "nick_name": str(u.get("nick_name") or u.get("nickname") or "").strip(),
        "sec_uid": sec,
        "unique_id": str(u.get("unique_id") or u.get("short_id") or "").strip(),
        "fans_cnt": engine.to_int(u.get("fans_cnt") if u.get("fans_cnt") is not None else u.get("follower_count")),
        "like_cnt": engine.to_int(u.get("like_cnt") if u.get("like_cnt") is not None else u.get("total_favorited")),
        "publish_cnt": engine.to_int(u.get("publish_cnt") if u.get("publish_cnt") is not None else u.get("aweme_count")),
        "match_source": source,
    }


def _extract_user_search_candidates(resp: dict[str, Any], source: str) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _walk(node: Any, depth: int = 0) -> None:
        if depth > 6 or len(candidates) >= 30:
            return
        if isinstance(node, dict):
            if isinstance(node.get("user_info"), dict):
                cand = _normalize_user_candidate(node, source)
                if cand and cand["sec_uid"] not in seen:
                    seen.add(cand["sec_uid"])
                    candidates.append(cand)
                    return
            if any(k in node for k in ("sec_uid", "sec_user_id", "user_id")) and any(
                k in node for k in ("nick_name", "nickname")
            ):
                cand = _normalize_user_candidate(node, source)
                if cand and cand["sec_uid"] not in seen:
                    seen.add(cand["sec_uid"])
                    candidates.append(cand)
                    return
            for key in ("data", "user_list", "users", "objs", "business_data", "list"):
                if key in node:
                    _walk(node[key], depth + 1)
        elif isinstance(node, list):
            for child in node:
                _walk(child, depth + 1)

    _walk(resp.get("data"))
    return candidates


def _is_exact_account_match(user: dict[str, Any], query: str) -> bool:
    q = query.strip().lower()
    if not q:
        return False
    nick = str(user.get("nick_name") or "").strip().lower()
    uid = str(user.get("unique_id") or "").strip().lower()
    return nick == q or (bool(uid) and uid == q)


def _pick_best_account(users: list[dict[str, Any]], query: str) -> dict[str, Any]:
    exact = [u for u in users if _is_exact_account_match(u, query)]
    if exact:
        return max(exact, key=lambda u: int(u.get("fans_cnt") or 0))
    return max(users, key=lambda u: int(u.get("fans_cnt") or 0))


def _compute_video_metrics(videos: list[dict[str, Any]]) -> dict[str, Any]:
    if not videos:
        return {
            "sample_size": 0,
            "median_digg": 0,
            "avg_digg": 0,
            "max_digg": 0,
            "viral_threshold_digg": 0,
            "viral_count": 0,
            "viral_rate": 0.0,
            "avg_collect_to_like": None,
            "avg_comment_to_like": None,
            "avg_share_to_like": None,
            "top_hashtags": [],
            "top_videos": [],
        }

    diggs = [v["digg_count"] for v in videos]
    med = statistics.median(diggs)
    avg = sum(diggs) / len(diggs)
    viral_threshold = max(med * 2, 100)
    viral_videos = [v for v in videos if v["digg_count"] >= viral_threshold]

    total_digg = sum(diggs)
    total_collect = sum(v["collect_count"] for v in videos)
    total_comment = sum(v["comment_count"] for v in videos)
    total_share = sum(v["share_count"] for v in videos)

    tag_counter: Counter[str] = Counter()
    for v in videos:
        for tag in v.get("hashtags") or []:
            tag_counter[tag] += 1

    top_videos = sorted(videos, key=lambda v: v["digg_count"], reverse=True)[:5]

    return {
        "sample_size": len(videos),
        "median_digg": int(med),
        "avg_digg": round(avg, 1),
        "max_digg": max(diggs),
        "viral_threshold_digg": int(viral_threshold),
        "viral_count": len(viral_videos),
        "viral_rate": round(len(viral_videos) / len(videos), 4),
        "avg_collect_to_like": round(total_collect / total_digg, 4) if total_digg > 0 else None,
        "avg_comment_to_like": round(total_comment / total_digg, 4) if total_digg > 0 else None,
        "avg_share_to_like": round(total_share / total_digg, 4) if total_digg > 0 else None,
        "top_hashtags": [{"tag": t, "count": c} for t, c in tag_counter.most_common(10)],
        "top_videos": [
            {
                "aweme_id": v["aweme_id"],
                "desc": v["desc"][:90],
                "create_time": v["create_time"],
                "digg_count": v["digg_count"],
                "comment_count": v["comment_count"],
                "collect_count": v["collect_count"],
                "share_count": v["share_count"],
                "play_count": v.get("play_count") or None,
                "url": v["url"],
            }
            for v in top_videos
        ],
    }


def _extract_list_field(payload: dict[str, Any], *keys: str) -> list[Any]:
    cur: Any = payload.get("data")
    if isinstance(cur, list):
        return cur
    if isinstance(cur, dict):
        for k in keys:
            val = cur.get(k)
            if isinstance(val, list):
                return val
        inner = cur.get("data")
        if isinstance(inner, list):
            return inner
        if isinstance(inner, dict):
            for k in keys:
                val = inner.get(k)
                if isinstance(val, list):
                    return val
    return []


def run_competitor(
    *,
    query: str | None = None,
    sec_uid: str | None = None,
    profile_url: str | None = None,
    count: int = 20,
    sort: str = "latest",
    channel: str = "normal",
    with_fans: bool = False,
    portrait_options: list[int] | None = None,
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

    notes: list[str] = []
    engines_used: list[str] = []
    account: dict[str, Any] = {}
    videos: list[dict[str, Any]] = []
    fans_search_words: list[dict[str, Any]] = []
    fans_portraits: dict[str, Any] = {}
    fans_interest_topics: list[Any] = []
    fans_similar_accounts: list[Any] = []
    budget_tripped = False

    try:
        sec_target = engine.resolve_sec_uid_target(sec_uid=sec_uid, profile_url=profile_url, api=api)
    except engine.BudgetLimitError as exc:
        budget_tripped = True
        notes.append(str(exc))
        sec_target = {"sec_uid": engine.extract_sec_uid(sec_uid or "") or engine.extract_sec_uid(profile_url or ""), "resolved_via": None}
    resolved_sec_uid = sec_target.get("sec_uid")
    if sec_target.get("resolved_via") == "local_302":
        notes.append("已通过本地 302 跳转 0 成本解析出对标主页 sec_uid（省去链接解析 API 费用）。")

    # Commercial path via BeatAPI (no QR login required)
    if api.configured and not budget_tripped:
        engines_used.append("beatapi")

        if not resolved_sec_uid and query:
            hot_candidates: list[dict[str, Any]] = []
            try:
                search_resp = api.call("douyin.billboard.fetch_hot_account_search_list", {"keyword": query})
                raw_hot = _extract_list_field(search_resp, "user_list", "users", "objs")
                hot_candidates = [
                    c for item in raw_hot if (c := _normalize_user_candidate(item, "热榜账号库")) is not None
                ]
            except engine.BudgetLimitError as exc:
                budget_tripped = True
                notes.append(str(exc))
            except engine.EngineError as exc:
                notes.append(f"热榜账号搜索失败，将尝试全量用户搜索兜底：{exc}")

            has_exact_hot = any(_is_exact_account_match(u, query) for u in hot_candidates)
            all_candidates = list(hot_candidates)

            if not budget_tripped and (not hot_candidates or (not has_exact_hot and len(hot_candidates) < 3)):
                fallback_candidates: list[dict[str, Any]] = []
                for action_name, params, label in (
                    (
                        "douyin.search.fetch_user_search",
                        {"keyword": query, "cursor": 0, "douyin_user_fans": "", "douyin_user_type": "", "search_id": ""},
                        "全量用户搜索兜底",
                    ),
                    (
                        "douyin.search.fetch_user_search_v2",
                        {"keyword": query, "cursor": 0},
                        "全量用户搜索 V2 兜底",
                    ),
                ):
                    try:
                        u_resp = api.call(action_name, params)
                        parsed_users = _extract_user_search_candidates(u_resp, label)
                        if parsed_users:
                            fallback_candidates = parsed_users
                            break
                    except engine.BudgetLimitError as exc:
                        budget_tripped = True
                        notes.append(str(exc))
                        break
                    except engine.EngineError as exc:
                        notes.append(f"{label}调用失败：{exc}")

                seen_secs = {u["sec_uid"] for u in all_candidates}
                for cand in fallback_candidates:
                    if cand["sec_uid"] not in seen_secs:
                        seen_secs.add(cand["sec_uid"])
                        all_candidates.append(cand)

            if all_candidates:
                best = _pick_best_account(all_candidates, query)
                resolved_sec_uid = best["sec_uid"]
                match_source = best.get("match_source") or "热榜账号库"
                account = {
                    "nick_name": best.get("nick_name"),
                    "sec_uid": resolved_sec_uid,
                    "fans_cnt": best.get("fans_cnt"),
                    "like_cnt": best.get("like_cnt"),
                    "publish_cnt": best.get("publish_cnt"),
                    "matched_candidates": len(all_candidates),
                    "match_source": match_source,
                }
                notes.append(
                    f"账号定位命中渠道：{match_source}（匹配「{best.get('nick_name') or query}」，候选 {len(all_candidates)} 个）。"
                )
            elif not budget_tripped:
                notes.append(f"热榜账号库与全量用户搜索均未找到「{query}」，建议直接传对标主页链接或 `--sec-uid`。")

        if resolved_sec_uid and not budget_tripped:
            account.setdefault("sec_uid", resolved_sec_uid)
            sort_type = 1 if sort == "hot" else 0
            fetched_raw: list[dict[str, Any]] = []
            max_cursor = 0
            target_count = max(1, min(count, 60))
            active_channel = channel

            while len(fetched_raw) < target_count:
                batch_size = min(20, target_count - len(fetched_raw))
                try:
                    post_resp = api.call(
                        "douyin.app.v3.fetch_user_post_videos",
                        {
                            "sec_user_id": resolved_sec_uid,
                            "count": batch_size,
                            "max_cursor": max_cursor,
                            "sort_type": sort_type,
                            "channel": active_channel,
                        },
                    )
                except engine.BudgetLimitError as exc:
                    budget_tripped = True
                    notes.append(str(exc))
                    break
                except engine.EngineError as exc:
                    notes.append(f"主页作品拉取失败：{exc}")
                    break

                pdata = post_resp.get("data") if isinstance(post_resp.get("data"), dict) else {}
                batch = pdata.get("aweme_list") or []
                if not batch and max_cursor == 0 and active_channel == "normal":
                    active_channel = "lite"
                    notes.append("普通频道未返回作品，已自动切换 `channel=lite` 重试。")
                    continue
                if not batch:
                    break
                fetched_raw.extend(item for item in batch if isinstance(item, dict))
                has_more = bool(pdata.get("has_more"))
                next_cursor = int(pdata.get("max_cursor") or 0)
                if not has_more or next_cursor == max_cursor or next_cursor == 0:
                    break
                max_cursor = next_cursor

            videos = [engine.normalize_aweme(item) for item in fetched_raw[:target_count]]
            if videos and not account.get("nick_name"):
                account["nick_name"] = videos[0].get("author_nickname")

            if with_play_stats and videos and not budget_tripped:
                ids = [v["aweme_id"] for v in videos[:20] if v.get("aweme_id")]
                if ids:
                    try:
                        stats_resp = api.call("douyin.xingtu_v2.multi_get_item_stats", {"item_ids": ids})
                        items = _extract_list_field(stats_resp, "items", "item_list")
                        stats_by_id: dict[str, dict[str, Any]] = {}
                        for entry in items:
                            if isinstance(entry, dict):
                                eid = str(entry.get("item_id") or entry.get("aweme_id") or "")
                                st = entry.get("stats") if isinstance(entry.get("stats"), dict) else entry
                                if eid:
                                    stats_by_id[eid] = st
                        for v in videos:
                            st = stats_by_id.get(v["aweme_id"])
                            w = engine.to_int(st.get("watch_cnt")) if isinstance(st, dict) else None
                            if w is not None:
                                v["play_count"] = w
                    except engine.BudgetLimitError as exc:
                        budget_tripped = True
                        notes.append(str(exc))
                    except engine.EngineError as exc:
                        notes.append(f"批量真实播放量补全失败：{exc}")

            if with_fans and not budget_tripped:
                try:
                    w_resp = api.call(
                        "douyin.billboard.fetch_hot_account_fans_interest_search_list",
                        {"sec_uid": resolved_sec_uid},
                    )
                    raw_words = _extract_list_field(w_resp, "word_list", "list")
                    fans_search_words = [
                        {"word": w.get("word"), "hot_score": w.get("hot_score")}
                        for w in raw_words[:15]
                        if isinstance(w, dict) and w.get("word")
                    ]
                except engine.BudgetLimitError as exc:
                    budget_tripped = True
                    notes.append(str(exc))
                except engine.EngineError as exc:
                    notes.append(f"粉丝近 3 天热搜词拉取失败：{exc}")

                opts = portrait_options or [2]
                for opt in opts:
                    if budget_tripped:
                        break
                    label = PORTRAIT_OPTIONS.get(opt, f"option_{opt}")
                    try:
                        p_resp = api.call(
                            "douyin.billboard.fetch_hot_account_fans_portrait_list",
                            {"sec_uid": resolved_sec_uid, "option": opt},
                        )
                        fans_portraits[label] = _normalize_portrait(p_resp.get("data"))
                    except engine.BudgetLimitError as exc:
                        budget_tripped = True
                        notes.append(str(exc))
                        break
                    except engine.EngineError as exc:
                        notes.append(f"粉丝画像（{label}）拉取失败：{exc}")

                if not budget_tripped:
                    try:
                        t_resp = api.call(
                            "douyin.billboard.fetch_hot_account_fans_interest_topic_list",
                            {"sec_uid": resolved_sec_uid},
                        )
                        raw_topics = _extract_list_field(t_resp, "topic_list", "list")[:10]
                        fans_interest_topics = [_normalize_topic(t) for t in raw_topics]
                    except engine.BudgetLimitError as exc:
                        budget_tripped = True
                        notes.append(str(exc))
                    except engine.EngineError as exc:
                        notes.append(f"粉丝兴趣话题拉取失败：{exc}")

                if not budget_tripped:
                    try:
                        a_resp = api.call(
                            "douyin.billboard.fetch_hot_account_fans_interest_account_list",
                            {"sec_uid": resolved_sec_uid},
                        )
                        raw_accs = _extract_list_field(a_resp, "user_list", "account_list", "list")
                        fans_similar_accounts = [
                            {
                                "nick_name": a.get("nick_name") or a.get("nickname"),
                                "fans_cnt": a.get("fans_cnt") or a.get("follower_count"),
                                "sec_uid": a.get("sec_uid") or a.get("user_id"),
                            }
                            for a in raw_accs[:10]
                            if isinstance(a, dict)
                        ]
                    except engine.BudgetLimitError as exc:
                        budget_tripped = True
                        notes.append(str(exc))
                    except engine.EngineError as exc:
                        notes.append(f"粉丝相似关注账号拉取失败：{exc}")

    elif not api.configured:
        # Free fallback via official CLI V3 search
        cli_auth = cli.auth_status()
        if cli_auth["installed"] and cli_auth["logged_in"] and query:
            engines_used.append("douyin-open-cli")
            u_resp = cli.run_readonly(["search", "users", "--keyword", query, "--count", "5"])
            v_resp = cli.run_readonly(["search", "video", "--keyword", query, "--count", str(min(count, 10))])
            raw_vids = (v_resp.get("data") or {}).get("video_list") or []
            if isinstance(raw_vids, list):
                videos = [engine.normalize_aweme(item) for item in raw_vids if isinstance(item, dict)]
            account = {"nick_name": query, "cli_user_search_ok": bool(u_resp.get("ok"))}
            notes.append(
                f"当前为免费 CLI 降级模式：仅通过 V3 搜索返回公开关键词样本；如需免扫码拉完整主页作品、粉丝近 3 天热搜词与粉丝画像，请{engine.BEATAPI_BIND_HINT}"
            )
        else:
            notes.append(
                f"未配置 BeatAPI Key 且官方 CLI 未登录：推荐{engine.BEATAPI_BIND_HINT}（免扫码全量深拆），或先运行 `douyin-open-cli auth login` 使用免费搜索样本模式。"
            )

    analytics = _compute_video_metrics(videos)
    status = "ok" if (account.get("sec_uid") or videos) else "degraded"

    return {
        "status": status,
        "query": query,
        "engines_used": engines_used,
        "beatapi_configured": api.configured,
        "account": account,
        "analytics": analytics,
        "fans_insights": {
            "interest_search_words_3d": fans_search_words,
            "portraits": fans_portraits,
            "interest_topics_3d": fans_interest_topics,
            "similar_accounts": fans_similar_accounts,
        },
        "notes": notes,
        "cost": tracker.summary_dict(),
        "cost_summary": tracker.human_summary(),
    }


PORTRAIT_NAME_MAP: dict[str, str] = {
    "male": "男性",
    "female": "女性",
}


def _normalize_portrait(raw: Any) -> list[dict[str, Any]]:
    """Extract clean [{name, value}] list from billboard portrait payloads."""
    node = raw
    for key in ("data", "portrait", "portrait_data"):
        if isinstance(node, dict) and key in node:
            node = node[key]
    if isinstance(node, dict):
        for val in node.values():
            if isinstance(val, list):
                node = val
                break
    if not isinstance(node, list):
        return []
    out: list[dict[str, Any]] = []
    for item in node[:10]:
        if not isinstance(item, dict):
            continue
        raw_name = str(item.get("name") or item.get("label") or item.get("key") or item.get("desc") or "").strip()
        val = item.get("value") if item.get("value") is not None else item.get("ratio") or item.get("percent")
        if raw_name:
            out.append({"name": PORTRAIT_NAME_MAP.get(raw_name.lower(), raw_name), "value": val})
    return out


def _normalize_topic(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {"topic_name": str(raw)}
    base = raw.get("challenge_base_info") if isinstance(raw.get("challenge_base_info"), dict) else raw
    cdata = raw.get("challenge_data") if isinstance(raw.get("challenge_data"), dict) else {}
    return {
        "topic_name": str(base.get("challenge_name") or base.get("topic_name") or base.get("name") or "").strip(),
        "play_cnt": base.get("play_cnt") or cdata.get("play_cnt"),
        "avg_play_cnt": base.get("avg_play_cnt") or cdata.get("plav_avg"),
        "publish_cnt": base.get("publish_cnt") or cdata.get("publish_cnt"),
    }


def _summarize_portrait_items(items: Any) -> str:
    if not isinstance(items, list):
        items = _normalize_portrait(items)
    parts: list[str] = []
    for item in items[:8]:
        if isinstance(item, dict):
            name = item.get("name") or "?"
            val = item.get("value")
            if isinstance(val, float) and val <= 1.0:
                parts.append(f"{name} {val * 100:.1f}%")
            elif val is not None:
                parts.append(f"{name} {val}")
    return " / ".join(parts) if parts else "暂无数据"


def render_human(res: dict[str, Any]) -> str:
    acc = res["account"]
    an = res["analytics"]
    fi = res["fans_insights"]
    title = acc.get("nick_name") or res.get("query") or acc.get("sec_uid") or "未知账号"

    lines = [
        f"# 对标账号商业级深拆 · {title}",
        "",
        f"- **引擎路由**：{', '.join(res['engines_used']) if res['engines_used'] else '无可用引擎（降级）'}",
        f"- **账号基础盘**：粉丝 {engine.format_count(acc.get('fans_cnt'))} | 获赞 {engine.format_count(acc.get('like_cnt'))} | 作品总数 {engine.format_count(acc.get('publish_cnt'))}",
        "",
        f"## 作品数据盘点（样本 {an['sample_size']} 条）",
        f"- 点赞中位数：**{engine.format_count(an['median_digg'])}** | 均值：{engine.format_count(an['avg_digg'])} | 最高：{engine.format_count(an['max_digg'])}",
        f"- 爆款率（>=2x中位数，阈值 {engine.format_count(an['viral_threshold_digg'])}）：**{engine.format_percent(an['viral_rate'], is_ratio=True)}**（{an['viral_count']}/{an['sample_size']}）",
        f"- 互动结构：藏赞比 {engine.format_percent(an['avg_collect_to_like'], is_ratio=True) if an['avg_collect_to_like'] is not None else '-'} | 评赞比 {engine.format_percent(an['avg_comment_to_like'], is_ratio=True) if an['avg_comment_to_like'] is not None else '-'} | 转赞比 {engine.format_percent(an['avg_share_to_like'], is_ratio=True) if an['avg_share_to_like'] is not None else '-'}",
    ]
    if an["top_hashtags"]:
        tags = ", ".join(f"#{t['tag']}({t['count']})" for t in an["top_hashtags"][:8])
        lines.append(f"- 高频话题：{tags}")

    if an["top_videos"]:
        lines.append("")
        lines.append("## Top 5 爆款作品")
        for idx, v in enumerate(an["top_videos"], start=1):
            play_str = f" | 播放 {engine.format_count(v['play_count'])}" if v.get("play_count") else ""
            lines.append(
                f"{idx}. **{v['desc'] or '（无标题）'}** — 点赞 {engine.format_count(v['digg_count'])} | 收藏 {engine.format_count(v['collect_count'])} | 转发 {engine.format_count(v['share_count'])}{play_str} (`{v['aweme_id']}`)"
            )

    if fi["interest_search_words_3d"]:
        lines.append("")
        lines.append("## 粉丝近 3 天热搜词（选题金矿）")
        words = [f"{w['word']}({engine.format_count(w['hot_score'])})" for w in fi["interest_search_words_3d"][:12]]
        lines.append("- " + " · ".join(words))

    if fi["portraits"]:
        lines.append("")
        lines.append("## 粉丝画像")
        for label, raw in fi["portraits"].items():
            lines.append(f"- **{label}**：{_summarize_portrait_items(raw)}")

    if fi["interest_topics_3d"]:
        lines.append("")
        lines.append("## 粉丝近 3 天兴趣话题")
        topic_names = [
            f"#{t.get('topic_name')}（均播 {engine.format_count(t.get('avg_play_cnt'))}）"
            if isinstance(t, dict) and t.get("avg_play_cnt")
            else f"#{t.get('topic_name') if isinstance(t, dict) else t}"
            for t in fi["interest_topics_3d"][:8]
            if (isinstance(t, dict) and t.get("topic_name")) or isinstance(t, str)
        ]
        lines.append("- " + " · ".join(topic_names))

    if fi["similar_accounts"]:
        lines.append("")
        lines.append("## 粉丝还关注的相似对标")
        for idx, a in enumerate(fi["similar_accounts"][:8], start=1):
            lines.append(f"{idx}. {a.get('nick_name') or '-'}（粉丝 {engine.format_count(a.get('fans_cnt'))}）")

    if res["notes"]:
        lines.append("")
        lines.append("## 说明与提示")
        for note in res["notes"]:
            lines.append(f"- {note}")

    lines.append("")
    lines.append(f"> {res['cost_summary']}")
    return "\n".join(lines)


def parse_portrait_options(raw: str) -> list[int]:
    opts: list[int] = []
    for part in raw.split(","):
        p = part.strip()
        if not p:
            continue
        val = int(p)
        if val not in PORTRAIT_OPTIONS:
            raise argparse.ArgumentTypeError(f"portrait option must be in 1..8, got {val}")
        if val not in opts:
            opts.append(val)
    return opts or [2]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="对标账号商业级深拆（全量作品 + 粉丝热搜词 + 画像 + 相似账号）")
    parser.add_argument("--query", help="对标账号昵称或关键词")
    parser.add_argument("--sec-uid", help="直接传入账号 sec_uid / sec_user_id")
    parser.add_argument("--url", help="对标抖音主页分享链接")
    parser.add_argument("--count", type=int, default=20, help="拉取作品数量（默认 20，最大 60）")
    parser.add_argument("--sort", choices=["latest", "hot"], default="latest", help="作品排序：latest=最新，hot=最热")
    parser.add_argument("--channel", choices=["normal", "lite"], default="normal", help="作品拉取频道（normal 无数据时自动切 lite）")
    parser.add_argument("--with-fans", action="store_true", help="同步拉取粉丝近 3 天热搜词、粉丝画像、兴趣话题与相似对标")
    parser.add_argument(
        "--portrait-options",
        type=parse_portrait_options,
        default=[2],
        help="粉丝画像维度，逗号分隔 1~8（1手机价格 2性别 3年龄 4省份 5城市 6城市线级 7手机品牌 8兴趣标签，默认 2）",
    )
    parser.add_argument("--with-play-stats", action="store_true", help="额外批量拉取前 20 条作品真实播放量")
    parser.add_argument("--max-usd", type=float, default=None, help="单次运行 BeatAPI 预算上限（美元，默认 0.20，0=不限）")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON")
    parser.add_argument("--no-beatapi", action="store_true", help="禁用 BeatAPI（模拟免费 CLI 降级模式）")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if not (args.query or args.sec_uid or args.url):
        print("请提供 `--query <昵称>`、`--sec-uid <ID>` 或 `--url <主页链接>`。", file=sys.stderr)
        return 2
    res = run_competitor(
        query=args.query,
        sec_uid=args.sec_uid,
        profile_url=args.url,
        count=args.count,
        sort=args.sort,
        channel=args.channel,
        with_fans=args.with_fans,
        portrait_options=args.portrait_options,
        with_play_stats=args.with_play_stats,
        max_usd=args.max_usd,
        disable_beatapi=args.no_beatapi,
    )
    engine.print_output(res, render_human(res), args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
