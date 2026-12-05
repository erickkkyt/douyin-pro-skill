#!/usr/bin/env python3
"""Environment health check, zero-cost BeatAPI key verification, and secure key binding."""

from __future__ import annotations

import argparse
import getpass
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
    check_key: bool = False,
    cli: engine.DouyinCLIClient | None = None,
    key_file: Path | None = None,
) -> dict[str, Any]:
    cli = cli if cli is not None else engine.DouyinCLIClient()
    cli_status = cli.auth_status()
    ver_tuple = parse_semver(cli_status.get("version"))
    cli_is_v1_0_12_plus = bool(ver_tuple and ver_tuple >= (1, 0, 12))

    api_key, key_source = engine.resolve_beatapi_key(disabled=disable_beatapi, key_file=key_file)
    api_configured = bool(api_key)
    auth_check: dict[str, Any] | None = None
    if check_key:
        auth_check = engine.check_beatapi_auth(api_key=api_key if api_configured else None, key_file=key_file)
        auth_check["key_source"] = key_source

    if cli_status["installed"] and cli_status["logged_in"] and api_configured:
        mode = "dual_engine_full"
        mode_label = "双引擎满血模式（BeatAPI 317 接口全量运营能力 + 官方 CLI 个人只读基底）"
    elif api_configured:
        mode = "beatapi_only"
        mode_label = "免扫码全量模式（BeatAPI 已就绪；可直接使用全站搜索/拆解/评论/对标/榜单/无水印下载）"
    elif cli_status["installed"] and cli_status["logged_in"]:
        mode = "cli_free_only"
        mode_label = "纯官方 CLI 个人只读模式（仅支持查自己作品、自己收藏夹与自己视频文稿；未配置 BeatAPI Key）"
    elif cli_status["installed"]:
        mode = "cli_installed_not_logged_in"
        mode_label = "待就绪（官方 CLI 已安装但未登录，且未配置 BeatAPI Key）"
    else:
        mode = "unconfigured"
        mode_label = "未就绪（未检测到 douyin-open-cli 且未配置 BeatAPI Key）"

    ffmpeg_path = shutil.which("ffmpeg")
    ffprobe_path = shutil.which("ffprobe")
    whisper_path = shutil.which("whisper-cli")
    whisper_model = engine.find_whisper_model()

    recommendations: list[str] = []
    if not api_configured:
        recommendations.append(
            f"官方 CLI v1.0.12 已下线站内搜索、他人作品详情/文稿与公开评论；如需全站搜视频/搜图文/搜用户、单条爆款拆解（含真实播放量与评论）、免扫码对标深拆、低粉爆款榜及无水印下载，请{engine.BEATAPI_BIND_HINT}"
        )
    if not cli_status["installed"]:
        recommendations.append(
            "可选：如需免费查自己作品列表与导入自己抖音收藏夹，可安装官方 CLI：https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli/douyin-open-cli-installation-guide.md"
        )
    elif not cli_status["logged_in"]:
        recommendations.append("可选：如需免费查自己作品列表与导出自己抖音收藏夹，请运行 `douyin-open-cli auth login` 扫码登录。")
    if not (ffmpeg_path and ffprobe_path):
        recommendations.append("建议安装 ffmpeg/ffprobe，用于无水印下载校验、成片发布前质检与本地音频提取。")
    if not (whisper_path and whisper_model):
        recommendations.append("如需提取任意公开爆款的完整口播逐字稿（补齐官方 CLI 锁死“仅限自己视频”的限制），建议安装 whisper-cli 并配置 WHISPER_MODEL。")

    max_usd = engine.resolve_max_usd()
    return {
        "mode": mode,
        "mode_label": mode_label,
        "engines": {
            "douyin_open_cli": {
                "installed": cli_status["installed"],
                "binary": cli_status["binary"],
                "version": cli_status["version"],
                "is_v1_0_12_plus": cli_is_v1_0_12_plus,
                "logged_in": cli_status["logged_in"],
                "credential_status": cli_status["credential_status"],
                "missing_scopes_count": cli_status.get("missing_scopes_count", 0),
                "capabilities": ["video list (自己作品)", "user favorites (自己收藏夹)", "video text (仅限自己视频)"],
            },
            "beatapi": {
                "configured": api_configured,
                "key_source": key_source,
                "endpoint": f"{(os.environ.get('BEATAPI_API_BASE') or engine.DEFAULT_BEATAPI_BASE).rstrip('/')}/v1/social-data/call",
                "douyin_actions_available": 317,
                "default_max_usd": str(max_usd) if max_usd is not None else "unlimited",
                "auth_check": auth_check,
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


def run_bind_key(
    *,
    raw_key: str,
    storage: str = "auto",
    key_file: Path | None = None,
    api_base: str | None = None,
) -> dict[str, Any]:
    """Validate a BeatAPI key at $0 cost via GET /v1/usage, then persist securely."""
    cleaned = (raw_key or "").strip()
    if not cleaned:
        return {
            "status": "error",
            "authenticated": False,
            "saved": False,
            "message": f"未收到有效的 API Key。请先前往 {engine.BEATAPI_SIGNUP_URL} 创建 Key 后重试。",
        }
    check = engine.check_beatapi_auth(api_key=cleaned, api_base=api_base)
    if not check.get("authenticated"):
        return {
            "status": "auth_failed",
            "authenticated": False,
            "saved": False,
            "http_status": check.get("http_status", 0),
            "message": f"Key 未通过 0 成本连通校验，已拒绝写入本机：{check.get('message')}",
        }
    saved = engine.save_beatapi_key(cleaned, storage=storage, key_file=key_file)
    return {
        "status": "ok",
        "authenticated": True,
        "saved": True,
        "http_status": check.get("http_status", 200),
        "storage": saved["storage"],
        "location": saved["location"],
        "message": (
            f"BeatAPI Key 校验通过并已永久安全保存至 {saved['location']}（新终端/新窗口均自动生效，"
            "单次运行默认有 $0.20 预算安全熔断）。"
        ),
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
    api_state = f"已就绪（来源: {api['key_source']}，覆盖 317 个抖音接口，单次熔断上限 ${api['default_max_usd']}）" if api["configured"] else "未配置（免费降级模式）"
    lines = [
        "# Douyin Pro Skill 环境体检报告",
        "",
        f"- **当前运行模式**：{report['mode_label']}",
        f"- **引擎 A · 官方免费 CLI (`douyin-open-cli`)**：{cli_state}",
        f"- **引擎 B · 商业增强 (`BeatAPI Social Data`)**：{api_state}",
        f"- **本地音视频工具**：ffmpeg={'可用' if tools['ffmpeg'] else '缺失'} | ffprobe={'可用' if tools['ffprobe'] else '缺失'} | whisper-cli={'可用' if tools['whisper_cli'] else '缺失'} | Whisper 模型={'已就绪' if tools['whisper_model_found'] else '未配置'}",
    ]
    auth_check = api.get("auth_check")
    if isinstance(auth_check, dict):
        mark = "✅ 已认证" if auth_check.get("authenticated") else "❌ 校验未通过"
        lines.append(
            f"- **BeatAPI 0 成本在线校验 (`GET /v1/usage`)**：{mark}（来源: `{auth_check.get('key_source')}`, HTTP {auth_check.get('http_status')}）— {auth_check.get('message')}"
        )
    lines.extend(
        [
            "",
            "## 能力可用性速览",
            f"- 免费个人只读（查自己作品 / 导出自己抖音收藏夹 / 查自己视频文稿）：{'✅ 可用' if cli['logged_in'] else '⏸ 可选，需先扫码 `douyin-open-cli auth login`'}",
            f"- BeatAPI 全量接管（全站搜视频/图文/用户、公开作品详情+真实播放量、高赞评论与楼中楼、免扫码对标深拆+粉丝热搜词/画像、低粉爆款榜、无水印原片下载）：{'✅ 可用' if api['configured'] else '🔒 需绑定 BeatAPI Key（https://beatapi.io）解锁'}",
            "- 账号写操作（自动投稿 / 本人代回评论 / AI 分身）：⚠️ 官方 CLI v1.0.10–1.0.12 已全面下线，本工具专注只读数据与本地发布前质检，不触碰账号风控写操作。",
        ]
    )
    if report["recommendations"]:
        lines.append("")
        lines.append("## 下一步建议")
        for idx, rec in enumerate(report["recommendations"], start=1):
            lines.append(f"{idx}. {rec}")
    return "\n".join(lines)


def render_bind_human(res: dict[str, Any]) -> str:
    icon = "✅" if res.get("saved") else "❌"
    lines = [
        "# BeatAPI Key 安全持久化绑定",
        "",
        f"- **结果**：{icon} `{res.get('status')}`",
        f"- **说明**：{res.get('message')}",
    ]
    if res.get("saved"):
        lines.append(f"- **存储方式**：`{res.get('storage')}`（`{res.get('location')}`）")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="检查 douyin-pro-skill 双引擎状态、校验并安全持久化绑定 BeatAPI Key")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON")
    parser.add_argument("--no-beatapi", action="store_true", help="忽略 BeatAPI Key（模拟零门槛免费模式）")
    parser.add_argument("--check-key", action="store_true", help="对当前已配置的 BeatAPI Key 执行 0 成本在线连通校验（GET /v1/usage）")
    parser.add_argument("--bind-key", action="store_true", help="交互式安全输入 BeatAPI Key，0 成本验活后永久保存（不落 shell 历史）")
    parser.add_argument("--bind-key-stdin", action="store_true", help="从标准输入 stdin 读取 BeatAPI Key，0 成本验活后永久保存")
    parser.add_argument(
        "--storage",
        choices=["auto", "file", "keychain"],
        default="auto",
        help="绑定时的持久化位置：auto（macOS 优先 Keychain，其他系统 0600 文件）/ file / keychain",
    )
    parser.add_argument("--key-file", help="可选自定义配置文件路径（默认 ~/.config/douyin-pro-skill/beatapi_key）")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    key_file = Path(args.key_file).expanduser().resolve() if args.key_file else None

    if args.bind_key or args.bind_key_stdin:
        if args.bind_key_stdin:
            raw_key = sys.stdin.read().strip()
        elif not sys.stdin.isatty():
            raw_key = sys.stdin.read().strip()
        else:
            raw_key = getpass.getpass("请输入 BeatAPI Key（输入不回显，0 成本校验通过后自动安全保存）: ").strip()
        res = run_bind_key(raw_key=raw_key, storage=args.storage, key_file=key_file)
        engine.print_output(res, render_bind_human(res), args.json)
        return 0 if res.get("saved") else 1

    if args.check_key:
        key, source = engine.resolve_beatapi_key(disabled=args.no_beatapi, key_file=key_file)
        res = engine.check_beatapi_auth(api_key=key if key else None, key_file=key_file)
        res["key_source"] = source
        human = "\n".join(
            [
                "# BeatAPI Key 0 成本在线连通校验",
                "",
                f"- **认证状态**：{'✅ 已通过' if res['authenticated'] else '❌ 未通过'}（HTTP {res['http_status']}）",
                f"- **凭据来源**：`{res['key_source']}`（绝不回显明文 Key）",
                f"- **校验端点**：`{res['endpoint']}`",
                f"- **说明**：{res['message']}",
            ]
        )
        engine.print_output(res, human, args.json)
        return 0 if res["authenticated"] else 1

    report = run_doctor(disable_beatapi=args.no_beatapi, key_file=key_file)
    engine.print_output(report, render_human(report), args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
