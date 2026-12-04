#!/usr/bin/env python3
"""Environment & dual-engine health check for douyin-pro-skill."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine  # noqa: E402


def parse_semver(ver: str | None) -> tuple[int, int, int] | None:
    if not ver:
        return None
    parts = ver.split(".")
    if len(parts) < 3:
        return None
    try:
        return (int(parts[0]), int(parts[1]), int(parts[2]))
    except ValueError:
        return None


def run_doctor(
    *,
    disable_beatapi: bool = False,
    cli: engine.DouyinCLIClient | None = None,
) -> dict[str, Any]:
    cli = cli if cli is not None else engine.DouyinCLIClient()
    cli_status = cli.auth_status()
    ver_tuple = parse_semver(cli_status.get("version"))
    cli_meets_106 = bool(ver_tuple and ver_tuple >= (1, 0, 6))

    api_key, key_source = engine.resolve_beatapi_key(disabled=disable_beatapi)
    api_configured = bool(api_key)

    ffmpeg_path = shutil.which("ffmpeg")
    ffprobe_path = shutil.which("ffprobe")
    whisper_path = shutil.which("whisper-cli")
    whisper_model = engine.find_whisper_model()

    if cli_status["installed"] and cli_status["logged_in"] and api_configured:
        mode = "dual_engine_full"
        mode_label = "双引擎满血模式（官方 CLI 免费基底 + BeatAPI 商业数据增强）"
    elif api_configured:
        mode = "beatapi_only"
        mode_label = "商业数据模式（BeatAPI 已就绪；官方 CLI 尚未扫码登录）"
    elif cli_status["installed"] and cli_status["logged_in"]:
        mode = "cli_free_only"
        mode_label = "零门槛免费模式（官方 CLI 已登录；未配置 BeatAPI Key）"
    elif cli_status["installed"]:
        mode = "cli_installed_not_logged_in"
        mode_label = "待就绪（官方 CLI 已安装但未登录，且未配置 BeatAPI Key）"
    else:
        mode = "unconfigured"
        mode_label = "未就绪（未检测到 douyin-open-cli 且未配置 BeatAPI Key）"

    recommendations: list[str] = []
    if not cli_status["installed"]:
        recommendations.append(
            "安装官方免费 CLI（v1.0.6+）：参考官方安装指南 https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli/douyin-open-cli-installation-guide.md"
        )
    elif not cli_meets_106:
        recommendations.append(
            f"当前 douyin-open-cli 版本为 {cli_status.get('version')}，建议运行 `douyin-open-cli self update` 升级到 1.0.6+ 以支持 V3 搜索与自建卡片分身。"
        )
    if cli_status["installed"] and not cli_status["logged_in"]:
        recommendations.append("如需免费拉文稿/搜 V3/安全投稿/管 AI 分身，请运行 `douyin-open-cli auth login` 扫码登录。")
    if not api_configured:
        recommendations.append(
            "如需真实播放量/互动率、免扫码全量对标拆解、粉丝近3天热搜词、低粉爆款榜、无水印原片下载，请设置环境变量 `export BEATAPI_API_KEY=...`。"
        )
    if not (ffmpeg_path and ffprobe_path):
        recommendations.append("建议安装 ffmpeg/ffprobe，用于下载校验、投稿超时预检与本地音频提取。")
    if not (whisper_path and whisper_model):
        recommendations.append("如需对 20% 缺文稿视频做离线语音转写，可安装 whisper-cli 并配置 WHISPER_MODEL。")

    return {
        "mode": mode,
        "mode_label": mode_label,
        "engines": {
            "douyin_open_cli": {
                "installed": cli_status["installed"],
                "binary": cli_status["binary"],
                "version": cli_status["version"],
                "meets_v1_0_6": cli_meets_106,
                "logged_in": cli_status["logged_in"],
                "credential_status": cli_status["credential_status"],
                "missing_scopes_count": cli_status.get("missing_scopes_count", 0),
            },
            "beatapi": {
                "configured": api_configured,
                "key_source": key_source,
                "endpoint": f"{(os.environ.get('BEATAPI_API_BASE') or engine.DEFAULT_BEATAPI_BASE).rstrip('/')}/v1/social-data/call",
                "douyin_actions_available": 317,
            },
        },
        "local_media_tools": {
            "ffmpeg": bool(ffmpeg_path),
            "ffprobe": bool(ffprobe_path),
            "whisper_cli": bool(whisper_path),
            "whisper_model_found": bool(whisper_model),
        },
        "recommendations": recommendations,
    }


def render_human(report: dict[str, Any]) -> str:
    cli = report["engines"]["douyin_open_cli"]
    api = report["engines"]["beatapi"]
    tools = report["local_media_tools"]

    cli_state = (
        f"已安装 v{cli['version']}（{'已登录' if cli['logged_in'] else '未登录: ' + str(cli['credential_status'])}）"
        if cli["installed"]
        else "未安装"
    )
    api_state = f"已就绪（来源: {api['key_source']}，覆盖 317 个抖音接口）" if api["configured"] else "未配置（免费降级模式）"
    lines = [
        "# Douyin Pro Skill 环境体检报告",
        "",
        f"- **当前运行模式**：{report['mode_label']}",
        f"- **引擎 A · 官方免费 CLI (`douyin-open-cli`)**：{cli_state}",
        f"- **引擎 B · 商业增强 (`BeatAPI Social Data`)**：{api_state}",
        f"- **本地音视频工具**：ffmpeg={'可用' if tools['ffmpeg'] else '缺失'} | ffprobe={'可用' if tools['ffprobe'] else '缺失'} | whisper-cli={'可用' if tools['whisper_cli'] else '缺失'} | Whisper 模型={'已就绪' if tools['whisper_model_found'] else '未配置'}",
        "",
        "## 能力可用性速览",
        f"- 免费文稿/画面描述/V3 搜索/投稿/评论/AI 分身：{'✅ 可用' if cli['logged_in'] else '⏸ 需先扫码 `douyin-open-cli auth login`'}",
        f"- 真实播放量 & 互动率 / 免扫码全量对标 / 粉丝热搜词 / 低粉爆款榜 / 无水印直下：{'✅ 可用' if api['configured'] else '🔒 需配置 `BEATAPI_API_KEY` 解锁'}",
    ]
    if report["recommendations"]:
        lines.append("")
        lines.append("## 下一步建议")
        for idx, rec in enumerate(report["recommendations"], start=1):
            lines.append(f"{idx}. {rec}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="检查 douyin-pro-skill 双引擎与本地工具状态")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON")
    parser.add_argument("--no-beatapi", action="store_true", help="忽略 BeatAPI Key（模拟零门槛免费模式）")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    report = run_doctor(disable_beatapi=args.no_beatapi)
    engine.print_output(report, render_human(report), args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
