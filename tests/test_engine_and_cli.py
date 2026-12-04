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

import avatar_guide  # noqa: E402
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
        return "1.0.6" if self._installed else None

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
    def __init__(self, *, configured: bool = True, responses: dict[str, dict] | None = None):
        super().__init__(api_key="dummy-test-value" if configured else "", disabled=not configured)
        self._responses = responses or {}
        self.called_actions: list[tuple[str, dict]] = []

    def call(self, action: str, params: dict | None = None) -> dict:
        if not self.configured:
            raise engine.EngineError("BeatAPI key not configured")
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

    def test_write_guard_blocks_all_mutations(self) -> None:
        cli = FakeCLI()
        blocked_commands = [
            ["video", "upload", "--file", "/tmp/a.mp4", "--yes"],
            ["video", "publish", "--video-id", "abc", "--title", "hi", "--yes"],
            ["comment", "create", "--video-id", "123", "--text", "hi", "--yes"],
            ["comment", "reply", "--video-id", "123", "--comment-id", "456", "--text", "hi", "--yes"],
            ["avatar", "create", "--yes"],
            ["avatar", "agreement", "confirm", "--agreed", "--yes"],
            ["avatar", "biz", "activate", "--biz-id", "format", "--yes"],
            ["high-code-avatar", "publish", "start", "--yes"],
            ["video", "get", "--video-id", "123", "--yes"],
        ]
        for cmd in blocked_commands:
            self.assertFalse(engine.DouyinCLIClient.is_read_only_command(cmd), f"Should block {cmd}")
            with self.assertRaises(engine.WriteGuardError):
                cli.run_readonly(cmd)

        self.assertTrue(engine.DouyinCLIClient.is_read_only_command(["video", "text", "--video-id", "123"]))
        self.assertTrue(engine.DouyinCLIClient.is_read_only_command(["avatar", "biz", "list"]))


class TestDualEngineWorkflows(unittest.TestCase):
    def test_breakdown_graceful_degradation_without_key(self) -> None:
        cli = FakeCLI(
            logged_in=True,
            responses={
                ("video", "get"): {
                    "ok": True,
                    "data": {
                        "VideoInfo": [
                            {
                                "aweme_id": "7481234567890123456",
                                "desc": "免费 CLI 测试视频",
                                "statistics": {"digg_count": 1200, "comment_count": 80, "collect_count": 300, "share_count": 100},
                            }
                        ]
                    },
                },
                ("video", "text"): {"ok": True, "data": {"high_quality_text": "这是免费拉取的完整口播文稿。"}},
            },
        )
        api = FakeBeatAPI(configured=False)
        res = breakdown.run_breakdown(item_id="7481234567890123456", cli=cli, api=api)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["engines_used"], ["douyin-open-cli"])
        self.assertEqual(res["transcript"]["text"], "这是免费拉取的完整口播文稿。")
        self.assertEqual(res["cost"]["total_price_usd"], "0.000")
        self.assertTrue(any("未配置 BEATAPI_API_KEY" in n for n in res["notes"]))

    def test_breakdown_28001007_triggers_fallback_and_play_count(self) -> None:
        cli = FakeCLI(
            logged_in=True,
            responses={
                ("video", "get"): {"ok": True, "data": {"VideoInfo": [{"aweme_id": "7481234567890123456", "desc": "无文稿爆款"}]}},
                ("video", "text"): {"ok": False, "error": {"code": "28001007", "message": "item_id not available"}},
            },
        )
        api = FakeBeatAPI(
            configured=True,
            responses={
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
                    cli=cli,
                    api=api,
                )

        self.assertTrue(res["transcript"]["missing_from_cli"])
        self.assertEqual(res["metrics"]["watch_cnt"], 500000)
        self.assertTrue(res["media_download"]["downloaded"])
        self.assertEqual(res["cost"]["total_price_usd"], "0.021")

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

    def test_radar_keyword_fallback_uses_video_search_v1(self) -> None:
        cli = FakeCLI(installed=True, logged_in=False)
        api = FakeBeatAPI(
            configured=True,
            responses={
                "douyin.search.fetch_video_search_v1": {
                    "status": "succeeded",
                    "usage": {"price_usd": "0.003"},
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
                }
            },
        )
        res = radar.run_radar(mode="keyword", keyword="AI编程", limit=5, cli=cli, api=api)
        self.assertEqual(res["status"], "ok")
        self.assertEqual([a for a, _ in api.called_actions], ["douyin.search.fetch_video_search_v1"])
        items = res["sections"]["keyword"]["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["aweme_id"], "7700000000000000001")
        self.assertEqual(items[0]["author_nickname"], "程序员老王")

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

    def test_creator_ops_publish_preflight_and_comment_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_video = Path(tmp) / "big_demo.mp4"
            fake_video.write_bytes(b"0" * 1024)
            draft_out = Path(tmp) / "publish.json"
            with patch.object(
                engine,
                "probe_video",
                return_value={
                    "exists": True,
                    "size_bytes": 180 * 1024 * 1024,
                    "size_mb": 180.0,
                    "ffprobe_available": True,
                    "valid_video": True,
                    "duration_sec": 95.0,
                    "width": 1080,
                    "height": 1920,
                },
            ):
                pub = creator_ops.run_preflight_publish(
                    video_file=str(fake_video),
                    title="测试安全投稿 #AI工具",
                    upload_mbps=10.0,
                    out_path=str(draft_out),
                )
            self.assertFalse(pub["executed_write"])
            self.assertEqual(pub["safety_gate"], "STOPPED_BEFORE_WRITE")
            self.assertEqual(pub["upload_estimate"]["risk"], "high_timeout_risk")
            self.assertIsNotNone(pub["upload_estimate"]["suggested_compress_cmd"])
            self.assertTrue(draft_out.is_file())
            saved = json.loads(draft_out.read_text(encoding="utf-8"))
            self.assertEqual(saved["private_status"], 1)

            state_file = Path(tmp) / "state.json"
            state_file.write_text(
                json.dumps({"replied_targets": {"7481234567890123456:999": {"at": "2026-12-04T10:00:00"}}}),
                encoding="utf-8",
            )
            cli = FakeCLI(installed=True, logged_in=False)
            guard = creator_ops.run_comment_guard(
                video_id="7481234567890123456",
                comment_id="999",
                draft_text="谢谢关注！",
                state_file=str(state_file),
                cli=cli,
            )
            self.assertFalse(guard["executed_write"])
            self.assertTrue(guard["duplicate_detected"])
            self.assertEqual(guard["status"], "blocked_duplicate_or_invalid")
            self.assertIsNone(guard["manual_command_after_confirmation"])

    def test_avatar_guide_maps_user_friendly_labels_and_hides_voice_id(self) -> None:
        cli = FakeCLI(
            installed=True,
            logged_in=True,
            responses={
                ("avatar", "biz", "list"): {
                    "ok": True,
                    "data": {"BizIdList": ["comment", "format"], "ExternalBizIdList": ["format"]},
                },
                ("avatar", "profile", "get"): {"ok": True, "data": {"OnlineProfile": "科技博主分身"}},
                ("avatar", "voice", "query"): {
                    "ok": True,
                    "data": {"has_avatar_voice": True, "generate_status": 2, "voice_id": "secret_internal_voice_999"},
                },
                ("high-code-avatar", "get"): {"ok": True, "data": {"Exists": True, "TemplateCodeURL": "https://example.com/tpl.zip"}},
                ("high-code-avatar", "publish", "status"): {"ok": True, "data": {"Publish": {"Status": "DEPLOYED"}}},
            },
        )
        res = avatar_guide.run_status(cli=cli)
        self.assertEqual(res["status"], "ok")
        self.assertTrue(res["has_basic_avatar"])
        scenes = {s["scene"]: s["runtime"] for s in res["activated_scenes"]}
        self.assertEqual(scenes["评论"], "官方托管")
        self.assertEqual(scenes["AI 聊天"], "自己写代码定制")
        self.assertNotIn("secret_internal_voice_999", json.dumps(res, ensure_ascii=False))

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


if __name__ == "__main__":
    unittest.main()
