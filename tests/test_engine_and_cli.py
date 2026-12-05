#!/usr/bin/env python3
"""Unit tests for douyin-pro-skill dual-engine core and all workflows."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import breakdown  # noqa: E402
import competitor  # noqa: E402
import creator_ops  # noqa: E402
import doctor  # noqa: E402
import download  # noqa: E402
import engine  # noqa: E402
import radar  # noqa: E402


class FakeCLI(engine.DouyinCLIClient):
    def __init__(self, *, installed: bool = True, logged_in: bool = True, responses: dict[tuple[str, ...], dict] | None = None):
        super().__init__(binary="/fake/douyin-open-cli" if installed else None)
        self._installed = installed
        self._logged_in = logged_in
        self._responses = responses or {}
        self.calls: list[list[str]] = []

    def version(self) -> str | None:
        return "1.0.12" if self._installed else None

    def auth_status(self) -> dict:
        return {
            "installed": self._installed,
            "binary": self.binary,
            "version": self.version(),
            "logged_in": self._logged_in,
            "credential_status": "ok" if self._logged_in else "missing",
            "missing_scopes": [],
            "missing_scopes_count": 0,
        }

    def run_readonly(self, args: list[str]) -> dict:
        if not self.is_read_only_command(args):
            raise engine.WriteGuardError(f"Blocked: {args}")
        self.calls.append(args)
        for prefix, resp in self._responses.items():
            if tuple(args[: len(prefix)]) == prefix:
                return resp
        return {"ok": True, "data": {}}


class FakeBeatAPI(engine.BeatAPIClient):
    def __init__(
        self,
        *,
        configured: bool = True,
        responses: dict[str, dict] | None = None,
        max_usd: float | None = None,
    ):
        super().__init__(
            api_key="dummy-test-value" if configured else "",
            max_usd=max_usd,
            disabled=not configured,
        )
        self._responses = responses or {}
        self.called_actions: list[tuple[str, dict]] = []

    def call(self, action: str, params: dict | None = None) -> dict:
        if not self.configured:
            raise engine.EngineError("BeatAPI key not configured")
        self.tracker.check_budget(action)
        params = params or {}
        self.called_actions.append((action, params))
        if action not in self._responses:
            raise engine.EngineError(f"No mock response for {action}")
        resp = self._responses[action]
        price = (resp.get("usage") or {}).get("price_usd", "0.003")
        self.tracker.record(
            action=action,
            status="succeeded",
            http_status=200,
            price_usd=price,
            request_id=resp.get("request_id", "req_mock"),
        )
        return resp


class TestEngineCore(unittest.TestCase):
    def test_cost_tracker_decimal_precision(self) -> None:
        tracker = engine.CostTracker()
        self.assertEqual(tracker.total_usd_str, "0.000")
        self.assertIn("100% 免费", tracker.human_summary())
        tracker.record(action="a1", status="succeeded", http_status=200, price_usd="0.003")
        tracker.record(action="a2", status="succeeded", http_status=200, price_usd="0.006")
        tracker.record(action="a3", status="succeeded", http_status=200, price_usd="0.015")
        self.assertEqual(tracker.total_usd_str, "0.024")
        self.assertEqual(tracker.summary_dict()["total_calls"], 3)
        self.assertIn("$0.024", tracker.human_summary())

    def test_link_and_id_extraction(self) -> None:
        self.assertEqual(
            engine.extract_item_id("https://www.douyin.com/video/7481234567890123456?from=web"),
            "7481234567890123456",
        )
        self.assertEqual(
            engine.extract_item_id("https://www.douyin.com/discover?modal_id=7481234567890123456"),
            "7481234567890123456",
        )
        self.assertEqual(engine.extract_item_id("7481234567890123456"), "7481234567890123456")
        self.assertEqual(
            engine.extract_url("3.58 复制打开抖音，看看这个视频 https://v.douyin.com/iRNBho6u/ 很好看！"),
            "https://v.douyin.com/iRNBho6u/",
        )
        self.assertEqual(
            engine.extract_sec_uid("https://www.douyin.com/user/MS4wLjABAAAA_testSecUid1234567890"),
            "MS4wLjABAAAA_testSecUid1234567890",
        )

    def test_write_guard_blocks_all_mutations_and_removed_v1012_commands(self) -> None:
        cli = FakeCLI()
        blocked_commands = [
            ["video", "upload", "--file", "/tmp/a.mp4", "--yes"],
            ["video", "publish", "--video-id", "abc", "--title", "hi", "--yes"],
            ["video", "get", "--video-id", "123"],
            ["search", "video", "--keyword", "AI"],
            ["comment", "list", "--video-id", "123"],
            ["comment", "create", "--video-id", "123", "--text", "hi", "--yes"],
            ["avatar", "biz", "list"],
            ["high-code-avatar", "get"],
            ["video", "text", "--video-id", "123", "--yes"],
        ]
        for cmd in blocked_commands:
            self.assertFalse(engine.DouyinCLIClient.is_read_only_command(cmd), f"Should block {cmd}")
            with self.assertRaises(engine.WriteGuardError):
                cli.run_readonly(cmd)

        for allowed in (
            ["auth", "status"],
            ["user", "favorites", "--count", "10"],
            ["video", "list", "--count", "10"],
            ["video", "text", "--video-id", "123"],
            ["video", "parse", "--video-id", "123"],
        ):
            self.assertTrue(engine.DouyinCLIClient.is_read_only_command(allowed), f"Should allow {allowed}")


class TestDualEngineWorkflows(unittest.TestCase):
    def test_breakdown_graceful_degradation_without_key_own_video_text(self) -> None:
        cli = FakeCLI(
            logged_in=True,
            responses={
                ("video", "text"): {"ok": True, "data": {"high_quality_text": "这是免费拉取的自有视频口播文稿。"}},
            },
        )
        api = FakeBeatAPI(configured=False)
        res = breakdown.run_breakdown(item_id="7481234567890123456", cli=cli, api=api)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["engines_used"], ["douyin-open-cli"])
        self.assertEqual(res["transcript"]["text"], "这是免费拉取的自有视频口播文稿。")
        self.assertEqual(res["cost"]["total_price_usd"], "0.000")
        self.assertTrue(any("https://beatapi.io" in n for n in res["notes"]))

    def test_breakdown_v1012_own_video_only_and_beatapi_comments_replies_words(self) -> None:
        cli = FakeCLI(
            logged_in=True,
            responses={
                ("video", "text"): {
                    "ok": False,
                    "data": {"err_no": 28001007, "err_msg": "只能查自己的视频"},
                    "error": {"code": "API_ERROR", "message": "err_no=28001007 message=只能查自己的视频"},
                },
            },
        )
        api = FakeBeatAPI(
            configured=True,
            responses={
                "douyin.app.v3.fetch_one_video": {
                    "status": "succeeded",
                    "usage": {"price_usd": "0.003"},
                    "data": {"aweme_detail": {"aweme_id": "7481234567890123456", "desc": "他人公开爆款"}},
                },
                "douyin.xingtu_v2.get_item_play_count": {
                    "status": "succeeded",
                    "usage": {"price_usd": "0.006"},
                    "data": {
                        "item": {
                            "stats": {
                                "watch_cnt": 500000,
                                "like_cnt": 25000,
                                "comment_cnt": 1200,
                                "favorite_cnt": 8000,
                                "share_cnt": 3000,
                                "interact_rate": 0.0744,
                            }
                        }
                    },
                },
                "douyin.app.v3.fetch_video_comments": {
                    "status": "succeeded",
                    "usage": {"price_usd": "0.003"},
                    "data": {"comments": [{"cid": "c100", "text": "求教程！", "digg_count": 320, "reply_comment_total": 12}]},
                },
                "douyin.app.v3.fetch_video_comment_replies": {
                    "status": "succeeded",
                    "usage": {"price_usd": "0.003"},
                    "data": {"comments": [{"cid": "r200", "text": "已整理在主页", "digg_count": 45}]},
                },
                "douyin.billboard.fetch_hot_comment_word_list": {
                    "status": "succeeded",
                    "usage": {"price_usd": "0.003"},
                    "data": {"data": {"word_list": [{"word": "怎么买", "weight": 98}, {"word": "链接", "weight": 85}]}},
                },
                "douyin.app.v3.fetch_video_high_quality_play_url": {
                    "status": "succeeded",
                    "usage": {"price_usd": "0.015"},
                    "data": {"original_video_url": "https://example.com/no_wm.mp4", "file_size_in_mb": 12.5},
                },
            },
        )
        with tempfile.TemporaryDirectory() as tmp:
            fake_mp4 = Path(tmp) / "douyin_7481234567890123456.mp4"
            fake_mp4.write_bytes(b"fake")
            with patch.object(engine, "download_file", return_value=fake_mp4), patch.object(
                engine, "probe_video", return_value={"exists": True, "size_mb": 12.5, "valid_video": True, "width": 1080, "height": 1920, "duration_sec": 45.0}
            ):
                res = breakdown.run_breakdown(
                    item_id="7481234567890123456",
                    output_dir=tmp,
                    auto_fallback_download=True,
                    with_comments=True,
                    reply_comment_id="c100",
                    with_comment_words=True,
                    cli=cli,
                    api=api,
                )

        self.assertTrue(res["transcript"]["missing_from_cli"])
        self.assertTrue(res["transcript"]["cli_own_video_only"])
        self.assertEqual(res["metrics"]["watch_cnt"], 500000)
        self.assertEqual(len(res["top_comments"]), 1)
        self.assertEqual(len(res["comment_replies"]), 1)
        self.assertEqual([w["word"] for w in res["comment_words"]], ["怎么买", "链接"])
        self.assertTrue(res["media_download"]["downloaded"])
        self.assertEqual(res["cost"]["total_price_usd"], "0.033")

    def test_breakdown_no_cli_default_skips_download_and_explicit_flag_triggers(self) -> None:
        cli = FakeCLI(installed=True, logged_in=False)
        responses = {
            "douyin.app.v3.fetch_one_video": {
                "status": "succeeded",
                "usage": {"price_usd": "0.003"},
                "data": {"aweme_detail": {"aweme_id": "7481234567890123456", "desc": "测试视频"}},
            },
            "douyin.xingtu_v2.get_item_play_count": {
                "status": "succeeded",
                "usage": {"price_usd": "0.006"},
                "data": {"item": {"stats": {"watch_cnt": "100000", "like_cnt": "5000", "interact_rate": "0.06"}}},
            },
            "douyin.app.v3.fetch_video_high_quality_play_url": {
                "status": "succeeded",
                "usage": {"price_usd": "0.015"},
                "data": {"original_video_url": "https://example.com/no_wm.mp4", "file_size_in_mb": 8.0},
            },
        }
        # 1) Default run without --download / --transcribe MUST NOT call high quality play url
        api_default = FakeBeatAPI(configured=True, responses=responses)
        res_default = breakdown.run_breakdown(item_id="7481234567890123456", cli=cli, api=api_default)
        actions_default = [a for a, _ in api_default.called_actions]
        self.assertNotIn("douyin.app.v3.fetch_video_high_quality_play_url", actions_default)
        self.assertFalse(res_default["media_download"]["downloaded"])
        self.assertEqual(res_default["cost"]["total_price_usd"], "0.009")
        self.assertTrue(any("省去 $0.015" in n for n in res_default["notes"]))

        # 2) Explicit --download triggers fetch_video_high_quality_play_url
        api_dl = FakeBeatAPI(configured=True, responses=responses)
        with tempfile.TemporaryDirectory() as tmp:
            fake_mp4 = Path(tmp) / "douyin_7481234567890123456.mp4"
            fake_mp4.write_bytes(b"fake")
            with patch.object(engine, "download_file", return_value=fake_mp4), patch.object(
                engine, "probe_video", return_value={"exists": True, "size_mb": 8.0, "valid_video": True}
            ):
                res_dl = breakdown.run_breakdown(
                    item_id="7481234567890123456", force_download=True, output_dir=tmp, cli=cli, api=api_dl
                )
        self.assertIn("douyin.app.v3.fetch_video_high_quality_play_url", [a for a, _ in api_dl.called_actions])
        self.assertTrue(res_dl["media_download"]["downloaded"])
        self.assertEqual(res_dl["cost"]["total_price_usd"], "0.024")

        # 3) Explicit --transcribe also triggers download + local transcription
        api_tr = FakeBeatAPI(configured=True, responses=responses)
        with tempfile.TemporaryDirectory() as tmp:
            fake_mp4 = Path(tmp) / "douyin_7481234567890123456.mp4"
            fake_mp4.write_bytes(b"fake")
            with patch.object(engine, "download_file", return_value=fake_mp4), patch.object(
                engine, "probe_video", return_value={"exists": True, "size_mb": 8.0, "valid_video": True}
            ), patch.object(
                engine, "transcribe_video_local", return_value={"ok": True, "text": "本地转写成功", "txt_path": "a.txt", "srt_path": "a.srt"}
            ):
                res_tr = breakdown.run_breakdown(
                    item_id="7481234567890123456", do_transcribe=True, output_dir=tmp, cli=cli, api=api_tr
                )
        self.assertIn("douyin.app.v3.fetch_video_high_quality_play_url", [a for a, _ in api_tr.called_actions])
        self.assertEqual(res_tr["transcript"]["text"], "本地转写成功")

    def test_radar_search_modes_use_beatapi_even_when_cli_logged_in(self) -> None:
        cli = FakeCLI(installed=True, logged_in=True)
        api = FakeBeatAPI(
            configured=True,
            responses={
                "douyin.search.fetch_video_search_v1": {
                    "status": "succeeded",
                    "usage": {"price_usd": "0.030"},
                    "data": {
                        "business_data": [
                            {
                                "data": {
                                    "aweme_info": {
                                        "aweme_id": "7700000000000000001",
                                        "desc": "AI编程真实案例拆解",
                                        "author": {"nickname": "程序员老王"},
                                        "statistics": {"digg_count": 3200, "comment_count": 120, "collect_count": 880, "share_count": 210},
                                    }
                                }
                            }
                        ]
                    },
                },
                "douyin.search.fetch_image_search_v3": {
                    "status": "succeeded",
                    "usage": {"price_usd": "0.030"},
                    "data": {
                        "data": [
                            {
                                "aweme_info": {
                                    "aweme_id": "7700000000000000002",
                                    "desc": "副业实操图文笔记",
                                    "author": {"nickname": "增长笔记"},
                                    "statistics": {"digg_count": 1800, "comment_count": 60, "collect_count": 900, "share_count": 80},
                                }
                            }
                        ]
                    },
                },
                "douyin.search.fetch_search_suggest": {
                    "status": "succeeded",
                    "usage": {"price_usd": "0.003"},
                    "data": {"sug_list": [{"content": "出海增长怎么获客"}, {"content": "出海增长案例"}]},
                },
            },
        )
        res_kw = radar.run_radar(mode="keyword", keyword="AI编程", limit=5, cli=cli, api=api)
        self.assertEqual(res_kw["status"], "ok")
        self.assertEqual(cli.calls, [])  # Never calls removed CLI `search video`
        self.assertEqual(res_kw["sections"]["keyword"]["items"][0]["aweme_id"], "7700000000000000001")

        res_img = radar.run_radar(mode="image-text", keyword="副业", limit=5, cli=cli, api=api)
        self.assertEqual(res_img["status"], "ok")
        self.assertEqual(res_img["sections"]["image-text"]["items"][0]["aweme_id"], "7700000000000000002")

        res_sug = radar.run_radar(mode="suggest", keyword="出海增长", limit=5, cli=cli, api=api)
        self.assertEqual(res_sug["status"], "ok")
        self.assertEqual([x["keyword"] for x in res_sug["sections"]["suggest"]["items"]], ["出海增长怎么获客", "出海增长案例"])

    def test_competitor_falls_back_to_user_search_when_hot_list_empty(self) -> None:
        cli = FakeCLI(installed=True, logged_in=False)
        api = FakeBeatAPI(
            configured=True,
            responses={
                "douyin.billboard.fetch_hot_account_search_list": {
                    "status": "succeeded",
                    "usage": {"price_usd": "0.003"},
                    "data": {"data": {"user_list": []}},
                },
                "douyin.search.fetch_user_search": {
                    "status": "succeeded",
                    "usage": {"price_usd": "0.003"},
                    "data": {
                        "user_list": [
                            {
                                "user_info": {
                                    "nickname": "花叔",
                                    "sec_uid": "MS4wLjABAAAA_huashu_mock_sec_uid",
                                    "follower_count": 85000,
                                    "total_favorited": 520000,
                                    "aweme_count": 64,
                                }
                            }
                        ]
                    },
                },
                "douyin.app.v3.fetch_user_post_videos": {
                    "status": "succeeded",
                    "usage": {"price_usd": "0.003"},
                    "data": {
                        "has_more": False,
                        "max_cursor": 0,
                        "aweme_list": [
                            {
                                "aweme_id": "7700000000000000009",
                                "desc": "用 AI 做产品实战",
                                "author": {"nickname": "花叔"},
                                "statistics": {"digg_count": 6500, "comment_count": 210, "collect_count": 1800, "share_count": 400},
                            }
                        ],
                    },
                },
            },
        )
        res = competitor.run_competitor(query="花叔", count=5, cli=cli, api=api)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(
            [a for a, _ in api.called_actions],
            [
                "douyin.billboard.fetch_hot_account_search_list",
                "douyin.search.fetch_user_search",
                "douyin.app.v3.fetch_user_post_videos",
            ],
        )
        self.assertEqual(res["account"]["sec_uid"], "MS4wLjABAAAA_huashu_mock_sec_uid")
        self.assertEqual(res["account"]["match_source"], "全量用户搜索兜底")
        self.assertEqual(res["analytics"]["sample_size"], 1)
        self.assertTrue(any("全量用户搜索兜底" in n for n in res["notes"]))

    def test_competitor_and_radar_without_key_do_not_crash(self) -> None:
        cli = FakeCLI(installed=True, logged_in=False)
        api = FakeBeatAPI(configured=False)
        comp = competitor.run_competitor(query="测试账号", cli=cli, api=api)
        self.assertEqual(comp["status"], "degraded")
        self.assertEqual(comp["cost"]["total_price_usd"], "0.000")

        rad = radar.run_radar(mode="low-fan", limit=5, cli=cli, api=api)
        self.assertEqual(rad["status"], "degraded")
        self.assertEqual(rad["cost"]["total_price_usd"], "0.000")

        dl = download.run_download(raw_input="7481234567890123456", api=api)
        self.assertEqual(dl["status"], "degraded")

    def test_creator_ops_v1012_review_favorites_and_local_qa(self) -> None:
        cli = FakeCLI(
            installed=True,
            logged_in=True,
            responses={
                ("video", "list"): {
                    "ok": True,
                    "data": {
                        "err_no": 0,
                        "data": {
                            "ItemIds": [7711959554170408226, 7711959558176001307],
                            "AwemeList": [
                                {
                                    "ItemInfo": {
                                        "BaseInfo": {
                                            "Id": 7711959558176001307,
                                            "CreateTime": 1795580523,
                                            "Desc": "拆解谷歌和AI搜索 #出海 #人工智能",
                                        },
                                        "ShareInfo": {"Url": "https://www.iesdouyin.com/share/video/7711959558176001307/"},
                                    }
                                }
                            ],
                        },
                    },
                },
                ("user", "favorites"): {
                    "ok": True,
                    "data": {
                        "err_no": 0,
                        "data": {
                            "ItemIds": [7714286302132752123],
                            "Items": [
                                {
                                    "ItemInfo": {
                                        "BaseInfo": {
                                            "Id": 7714286302132752123,
                                            "CreateTime": 1796122245,
                                            "Desc": "《脱稿思维》第四讲 #表达力提升",
                                        }
                                    }
                                }
                            ],
                        },
                    },
                },
            },
        )
        api_off = FakeBeatAPI(configured=False)
        rev = creator_ops.run_review(count=10, cli=cli, api=api_off)
        self.assertEqual(rev["status"], "ok")
        self.assertEqual(rev["summary"]["sample_size"], 2)
        self.assertEqual(rev["videos"][0]["aweme_id"], "7711959558176001307")
        self.assertIn("出海", rev["videos"][0]["hashtags"])

        fav = creator_ops.run_favorites(count=10, cli=cli, api=api_off)
        self.assertEqual(fav["status"], "ok")
        self.assertEqual(fav["count"], 1)
        self.assertEqual(fav["videos"][0]["aweme_id"], "7714286302132752123")
        self.assertIn("breakdown.py", fav["videos"][0]["breakdown_cmd"])

        with tempfile.TemporaryDirectory() as tmp:
            fake_video = Path(tmp) / "big_demo.mp4"
            fake_video.write_bytes(b"0" * 1024)
            with patch.object(
                engine,
                "probe_video",
                return_value={
                    "exists": True,
                    "size_bytes": 620 * 1024 * 1024,
                    "size_mb": 620.0,
                    "ffprobe_available": True,
                    "valid_video": True,
                    "duration_sec": 95.0,
                    "width": 1080,
                    "height": 1920,
                    "video_codec": "h264",
                },
            ):
                pub = creator_ops.run_preflight_publish(
                    video_file=str(fake_video),
                    title="测试本地成片质检 #AI工具",
                )
            self.assertFalse(pub["executed_write"])
            self.assertEqual(pub["status"], "qa_passed_for_manual_upload")
            self.assertEqual(pub["publish_portal"], "https://creator.douyin.com/")
            self.assertIsNotNone(pub["suggested_compress_cmd"])

    def test_doctor_no_beatapi_mode(self) -> None:
        rep = doctor.run_doctor(disable_beatapi=True)
        self.assertFalse(rep["engines"]["beatapi"]["configured"])
        self.assertEqual(rep["engines"]["beatapi"]["key_source"], "disabled")

    def test_string_numeric_xingtu_and_nested_portrait_topic_parsing(self) -> None:
        stats = engine.extract_xingtu_stats(
            {
                "data": {
                    "item": {
                        "stats": {
                            "watch_cnt": "11727000",
                            "like_cnt": "547000",
                            "comment_cnt": "12000",
                            "favorite_cnt": "90000",
                            "share_cnt": "45000",
                            "interact_rate": "0.059",
                        }
                    }
                }
            }
        )
        self.assertEqual(stats["watch_cnt"], 11727000)
        self.assertEqual(stats["like_cnt"], 547000)
        self.assertAlmostEqual(stats["interact_rate"], 0.059)

        portrait = competitor._normalize_portrait(
            {"code": 0, "data": {"option": "2", "portrait": {"portrait_data": [{"name": "male", "value": 0.6901}]}}}
        )
        self.assertEqual(portrait[0]["name"], "男性")
        self.assertIn("男性 69.0%", competitor._summarize_portrait_items(portrait))

        topic = competitor._normalize_topic(
            {
                "challenge_base_info": {"challenge_name": "科普", "avg_play_cnt": 83423, "play_cnt": 1000000},
                "trends": [{"datetime": 1, "value": 2}] * 90,
            }
        )
        self.assertEqual(topic["topic_name"], "科普")
        self.assertNotIn("trends", topic)
        self.assertEqual(engine.format_percent(2.2168, is_ratio=True), "221.68%")
        self.assertEqual(engine.format_percent(0.0406, is_ratio=True), "4.06%")

    def test_doctor_uninstalled_cli_recommends_official_guide(self) -> None:
        cli = FakeCLI(installed=False, logged_in=False)
        rep = doctor.run_doctor(disable_beatapi=True, cli=cli)
        self.assertEqual(rep["mode"], "unconfigured")
        joined = "\n".join(rep["recommendations"])
        self.assertIn(
            "https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli/douyin-open-cli-installation-guide.md",
            joined,
        )
        self.assertNotIn("github.com/bytedance", joined)

    def test_find_binary_windows_localappdata_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            win_local = tmp_path / "LocalAppData"
            win_bin = win_local / "douyin-open-cli" / "bin" / "douyin-open-cli.exe"
            win_bin.parent.mkdir(parents=True, exist_ok=True)
            win_bin.write_text("stub", encoding="utf-8")

            with patch.dict("os.environ", {"DOUYIN_OPEN_CLI_BIN": "", "LOCALAPPDATA": str(win_local)}, clear=False), \
                 patch("shutil.which", return_value=None), \
                 patch.object(Path, "home", return_value=tmp_path / "EmptyHome"):
                found = engine.DouyinCLIClient.find_binary()
            self.assertEqual(found, str(win_bin))

            # Also verify Path.home()/AppData/Local fallback when LOCALAPPDATA is unset
            home_dir = tmp_path / "WinHome"
            home_bin = home_dir / "AppData" / "Local" / "douyin-open-cli" / "bin" / "douyin-open-cli.exe"
            home_bin.parent.mkdir(parents=True, exist_ok=True)
            home_bin.write_text("stub", encoding="utf-8")
            with patch.dict("os.environ", {"DOUYIN_OPEN_CLI_BIN": "", "LOCALAPPDATA": ""}, clear=False), \
                 patch("shutil.which", return_value=None), \
                 patch.object(Path, "home", return_value=home_dir):
                found_home = engine.DouyinCLIClient.find_binary()
            self.assertEqual(found_home, str(home_bin))

    def test_local_302_short_url_resolution_and_beatapi_fallback(self) -> None:
        class _FakeHTTPResp:
            def __init__(self, final_url: str, body: bytes = b"") -> None:
                self._url = final_url
                self._body = body
                self.status = 200

            def geturl(self) -> str:
                return self._url

            def read(self) -> bytes:
                return self._body

            def __enter__(self) -> "_FakeHTTPResp":
                return self

            def __exit__(self, *args: object) -> None:
                return None

        # 1) Video short URL -> extracts item_id locally at $0 cost without touching BeatAPI
        api_zero = FakeBeatAPI(configured=True, responses={})
        with patch.object(
            engine,
            "urlopen",
            return_value=_FakeHTTPResp("https://www.douyin.com/video/7481234567890123456?from=share"),
        ):
            target = engine.resolve_aweme_target(
                raw_input="8.12 复制打开抖音 https://v.douyin.com/iRNBho6u/ 看看",
                api=api_zero,
            )
        self.assertEqual(target["item_id"], "7481234567890123456")
        self.assertEqual(target["resolved_via"], "local_302")
        self.assertEqual(api_zero.called_actions, [])

        # 2) User profile short URL -> extracts sec_uid locally at $0 cost without touching BeatAPI
        with patch.object(
            engine,
            "urlopen",
            return_value=_FakeHTTPResp("https://www.douyin.com/user/MS4wLjABAAAA_local302SecUid987654?from=share"),
        ):
            sec_res = engine.resolve_sec_uid_target(
                profile_url="https://v.douyin.com/userShort123/",
                api=api_zero,
            )
        self.assertEqual(sec_res["sec_uid"], "MS4wLjABAAAA_local302SecUid987654")
        self.assertEqual(sec_res["resolved_via"], "local_302")
        self.assertEqual(api_zero.called_actions, [])

        # 3) Local 302 failure gracefully falls back to BeatAPI
        api_fb = FakeBeatAPI(
            configured=True,
            responses={
                "douyin.app.v3.fetch_one_video_by_share_url": {
                    "status": "succeeded",
                    "usage": {"price_usd": "0.003"},
                    "data": {"aweme_detail": {"aweme_id": "7489999999999999999", "desc": "回退解析成功"}},
                },
                "douyin.web.get_sec_user_id": {
                    "status": "succeeded",
                    "usage": {"price_usd": "0.003"},
                    "data": {"sec_user_id": "MS4wLjABAAAA_apiFallbackSecUid"},
                },
            },
        )
        with patch.object(engine, "urlopen", side_effect=OSError("simulated network timeout")):
            fb_video = engine.resolve_aweme_target(raw_input="https://v.douyin.com/broken/", api=api_fb)
            fb_user = engine.resolve_sec_uid_target(profile_url="https://v.douyin.com/brokenUser/", api=api_fb)
        self.assertEqual(fb_video["item_id"], "7489999999999999999")
        self.assertEqual(fb_video["resolved_via"], "beatapi_share_url")
        self.assertEqual(fb_user["sec_uid"], "MS4wLjABAAAA_apiFallbackSecUid")
        self.assertEqual(fb_user["resolved_via"], "beatapi_web_sec_uid")

    def test_key_file_0600_priority_and_zero_cost_usage_check(self) -> None:
        secret_sample = "mock_demo_credential_do_not_echo_9988"
        env_sample = "mock_env_credential_higher_priority_7766"

        class _FakeUsageResp:
            def __init__(self, status: int, body: dict) -> None:
                self.status = status
                self._raw = json.dumps(body).encode("utf-8")

            def read(self) -> bytes:
                return self._raw

            def __enter__(self) -> "_FakeUsageResp":
                return self

            def __exit__(self, *args: object) -> None:
                return None

        with tempfile.TemporaryDirectory() as tmp:
            cfg_file = Path(tmp) / "douyin-pro-skill" / "beatapi_key"
            # 1) Auth failure MUST refuse to write file and never echo raw key
            with patch.object(engine, "urlopen", return_value=_FakeUsageResp(401, {"error": {"message": "invalid key"}})):
                fail_res = doctor.run_bind_key(raw_key=secret_sample, storage="file", key_file=cfg_file)
            self.assertFalse(fail_res["authenticated"])
            self.assertFalse(fail_res["saved"])
            self.assertFalse(cfg_file.exists())
            self.assertNotIn(secret_sample, json.dumps(fail_res, ensure_ascii=False))

            # 2) Auth success saves 0600 file and never echoes raw key
            with patch.object(engine, "urlopen", return_value=_FakeUsageResp(200, {"status": "ok"})):
                ok_res = doctor.run_bind_key(raw_key=secret_sample, storage="file", key_file=cfg_file)
            self.assertTrue(ok_res["authenticated"])
            self.assertTrue(ok_res["saved"])
            self.assertTrue(cfg_file.is_file())
            mode = cfg_file.stat().st_mode & 0o777
            self.assertEqual(mode, 0o600)
            self.assertNotIn(secret_sample, json.dumps(ok_res, ensure_ascii=False))

            # 3) Resolution priority: env > file > keychain
            with patch.dict("os.environ", {"BEATAPI_API_KEY": ""}, clear=False):
                k1, src1 = engine.resolve_beatapi_key(allow_keychain=False, key_file=cfg_file)
            self.assertEqual((k1, src1), (secret_sample, "file"))

            with patch.dict("os.environ", {"BEATAPI_API_KEY": env_sample}, clear=False):
                k2, src2 = engine.resolve_beatapi_key(allow_keychain=False, key_file=cfg_file)
            self.assertEqual((k2, src2), (env_sample, "env"))

            # 4) Zero-cost check_beatapi_auth on saved file never echoes raw key
            with patch.dict("os.environ", {"BEATAPI_API_KEY": ""}, clear=False), patch.object(
                engine, "urlopen", return_value=_FakeUsageResp(200, {"balance": "ok"})
            ):
                chk = engine.check_beatapi_auth(key_file=cfg_file)
            self.assertTrue(chk["authenticated"])
            self.assertEqual(chk["key_source"], "file")
            self.assertNotIn(secret_sample, json.dumps(chk, ensure_ascii=False))

    def test_budget_limit_circuit_breaker_preserves_partial_results(self) -> None:
        cli = FakeCLI(installed=True, logged_in=False)
        api = FakeBeatAPI(
            configured=True,
            max_usd=0.008,  # Allows 2 x $0.003 = $0.006, trips before 3rd call ($0.009 > $0.008)
            responses={
                "douyin.billboard.fetch_hot_account_search_list": {
                    "status": "succeeded",
                    "usage": {"price_usd": "0.003"},
                    "data": {
                        "data": {
                            "user_list": [
                                {"nick_name": "测试大V", "user_id": "MS4wLjABAAAA_budget_test", "fans_cnt": 500000}
                            ]
                        }
                    },
                },
                "douyin.app.v3.fetch_user_post_videos": {
                    "status": "succeeded",
                    "usage": {"price_usd": "0.003"},
                    "data": {
                        "has_more": False,
                        "max_cursor": 0,
                        "aweme_list": [
                            {
                                "aweme_id": "7700000000000000111",
                                "desc": "已拉取到的作品",
                                "author": {"nickname": "测试大V"},
                                "statistics": {"digg_count": 9999, "comment_count": 100, "collect_count": 300, "share_count": 80},
                            }
                        ],
                    },
                },
                "douyin.billboard.fetch_hot_account_fans_interest_search_list": {
                    "status": "succeeded",
                    "usage": {"price_usd": "0.003"},
                    "data": {"data": [{"word": "不应到达", "hot_score": 99}]},
                },
            },
        )
        res = competitor.run_competitor(query="测试大V", count=5, with_fans=True, cli=cli, api=api)
        # Must NOT crash and MUST keep already fetched account + videos
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["account"]["nick_name"], "测试大V")
        self.assertEqual(res["analytics"]["sample_size"], 1)
        self.assertEqual(res["fans_insights"]["interest_search_words_3d"], [])
        self.assertTrue(res["cost"]["budget_tripped"])
        self.assertEqual(res["cost"]["total_price_usd"], "0.006")
        self.assertTrue(any("--max-usd" in n and "预算安全熔断" in n for n in res["notes"]))

    def test_all_scripts_degradation_hints_include_beatapi_url(self) -> None:
        cli_off = FakeCLI(installed=True, logged_in=False)
        cli_on = FakeCLI(
            installed=True,
            logged_in=True,
            responses={
                ("video", "list"): {"ok": True, "data": {"data": {"ItemIds": [7700000000000000111], "AwemeList": []}}},
                ("user", "favorites"): {"ok": True, "data": {"data": {"ItemIds": [7700000000000000222], "Items": []}}},
                ("video", "text"): {"ok": True, "data": {"high_quality_text": "文稿"}},
            },
        )
        api_off = FakeBeatAPI(configured=False)

        doc_res = doctor.run_doctor(disable_beatapi=True, cli=cli_on)
        bd_res = breakdown.run_breakdown(item_id="7700000000000000111", cli=cli_on, api=api_off)
        comp_res = competitor.run_competitor(query="测试", cli=cli_off, api=api_off)
        rad_res = radar.run_radar(mode="keyword", keyword="AI", limit=3, cli=cli_on, api=api_off)
        dl_res = download.run_download(raw_input="7700000000000000111", api=api_off)
        rev_res = creator_ops.run_review(count=5, with_play_stats=True, cli=cli_on, api=api_off)
        fav_res = creator_ops.run_favorites(count=5, with_play_stats=True, cli=cli_on, api=api_off)

        for name, payload in (
            ("doctor", doc_res),
            ("breakdown", bd_res),
            ("competitor", comp_res),
            ("radar", rad_res),
            ("download", dl_res),
            ("creator_ops_review", rev_res),
            ("creator_ops_favorites", fav_res),
        ):
            blob = json.dumps(payload, ensure_ascii=False)
            self.assertIn("https://beatapi.io", blob, f"{name} degradation output missing https://beatapi.io")


if __name__ == "__main__":
    unittest.main()
