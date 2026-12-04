#!/usr/bin/env python3
"""Workflow 6: Official douyin-open-cli v1.0.6 AI Avatar & high-code-avatar assistant.

Read-only inspection + guided plans for both:
- 官方托管（零代码，默认）
- 自己写代码定制（high-code-avatar 自建卡片分身，支持服务卡/小程序卡/商品卡等）

Never auto-agrees legal agreements, never auto-mutates avatar scenes, never probes im_group_chat.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine  # noqa: E402


SCENE_LABELS: dict[str, str] = {
    "comment": "评论",
    "format": "AI 聊天",
    "im_doppe_single_chat": "私聊",
}


def run_status(cli: engine.DouyinCLIClient | None = None) -> dict[str, Any]:
    cli = cli or engine.DouyinCLIClient()
    auth = cli.auth_status()
    if not auth["installed"]:
        return {
            "status": "cli_not_installed",
            "message": "未检测到 `douyin-open-cli`，请先安装 v1.0.6+ 后再管理抖音 AI 分身。",
            "next_step": "安装官方 douyin-open-cli v1.0.6+ 并执行 `douyin-open-cli auth login`。",
        }
    if not auth["logged_in"]:
        return {
            "status": "not_logged_in",
            "cli_version": auth["version"],
            "message": "官方 CLI 当前未登录，无法查询账号的 AI 分身状态。",
            "next_step": "请先运行 `douyin-open-cli auth login` 扫码登录（授权全部默认 scope），再运行本命令。",
        }

    biz_resp = cli.run_readonly(["avatar", "biz", "list"])
    prof_resp = cli.run_readonly(["avatar", "profile", "get"])
    voice_resp = cli.run_readonly(["avatar", "voice", "query"])
    hc_resp = cli.run_readonly(["high-code-avatar", "get"])
    pub_resp = cli.run_readonly(["high-code-avatar", "publish", "status"])

    biz_data = biz_resp.get("data") if isinstance(biz_resp.get("data"), dict) else {}
    prof_data = prof_resp.get("data") if isinstance(prof_resp.get("data"), dict) else {}
    voice_data = voice_resp.get("data") if isinstance(voice_resp.get("data"), dict) else {}
    hc_data = hc_resp.get("data") if isinstance(hc_resp.get("data"), dict) else {}
    pub_data = pub_resp.get("data") if isinstance(pub_resp.get("data"), dict) else {}

    biz_ids = biz_data.get("BizIdList") if isinstance(biz_data.get("BizIdList"), list) else []
    ext_ids = set(biz_data.get("ExternalBizIdList") or []) if isinstance(biz_data.get("ExternalBizIdList"), list) else set()
    has_ext_field = "ExternalBizIdList" in biz_data

    scenes = []
    for bid in biz_ids:
        label = SCENE_LABELS.get(str(bid), str(bid))
        if has_ext_field:
            runtime = "自己写代码定制" if bid in ext_ids else "官方托管"
        else:
            runtime = "运行方式暂未确认"
        scenes.append({"scene": label, "runtime": runtime})

    has_profile = bool(prof_data.get("OnlineConfigKey") or prof_data.get("OnlineProfile"))
    has_avatar = bool(biz_ids or has_profile)

    # Privacy/spec rule: never expose raw voice_id / voice_type to user-facing output
    voice_ready = bool(voice_data.get("has_avatar_voice") and voice_data.get("generate_status") == 2)
    voice_status = "已就绪（可按需试听）" if voice_ready else (
        "生成中" if voice_data.get("generate_status") in {1, 4} else "未创建或暂未就绪"
    )

    publish_obj = pub_data.get("Publish") if isinstance(pub_data.get("Publish"), dict) else {}
    deploy_status = publish_obj.get("Status") or ("未上传代码包" if hc_data.get("Exists") is False else "暂未查到")

    if not has_avatar:
        next_step = "当前账号尚未创建基础分身。如要快速上手，先按官方托管创建基础分身并开通一个场景（例如 AI 聊天）。"
    elif not scenes:
        next_step = "基础分身已存在，但尚未开通任何场景（评论 / AI 聊天 / 私聊）。可先开通 AI 聊天体验效果。"
    else:
        next_step = "分身与场景已就绪，可直接打开抖音 App 对应入口体验；如需发服务卡/商品卡，可走 `plan --mode custom-card` 升级自建代码。"

    return {
        "status": "ok",
        "cli_version": auth["version"],
        "has_basic_avatar": has_avatar,
        "activated_scenes": scenes,
        "voice_status": voice_status,
        "custom_agent": {
            "code_uploaded": bool(hc_data.get("Exists")),
            "has_template_url": bool(hc_data.get("TemplateCodeURL")),
            "deploy_status": deploy_status,
        },
        "supported_scenes": ["评论", "AI 聊天", "私聊"],
        "unsupported_note": "CLI 不支持群聊场景，也不支持从命令行主动替分身发私信或发评论；所有分身互动均在抖音端内触发。",
        "next_step": next_step,
    }


def run_plan(mode: str) -> dict[str, Any]:
    if mode == "official":
        steps = [
            {
                "step": 1,
                "title": "检查现有分身状态（避免重复创建）",
                "command": "python3 scripts/avatar_guide.py status",
                "note": "已有基础分身直接复用，不重复执行 create。",
            },
            {
                "step": 2,
                "title": "创建基础分身（如尚未创建）",
                "command": "douyin-open-cli avatar create --yes   # 省略人设将按历史视频异步生成，耗时几分钟",
                "note": "如返回法律协议未确认，必须先展示协议链接并经本人明确同意后，再手动执行 `avatar agreement confirm --agreed --yes`。",
            },
            {
                "step": 3,
                "title": "按需克隆个人音色（可选）",
                "command": "douyin-open-cli avatar voice config",
                "note": "按返回文案录音（<=8MiB，m4a/mp3/wav）→ voice create → voice query 核对完成。",
            },
            {
                "step": 4,
                "title": "开通目标场景（评论 / AI 聊天 / 私聊）",
                "command": "douyin-open-cli avatar biz activate --biz-id format --yes   # format=AI聊天, comment=评论, im_doppe_single_chat=私聊",
                "note": "开通后用 `avatar biz list` 复核生效，再去抖音 App 端内触发体验。",
            },
        ]
        summary = "官方托管（零代码，默认）：开箱即用，由抖音官方提供大模型并托管运行，无需写代码或部署。"
    else:
        steps = [
            {
                "step": 1,
                "title": "获取官方 Node.js 18+ 代码工程模板",
                "command": "douyin-open-cli high-code-avatar get",
                "note": "从返回结果下载 TemplateCodeURL（或已发布 CodeArtifactURL）。内置开场白、推荐词与服务卡/小程序卡/多模态示例，零模型也能先跑通。",
            },
            {
                "step": 2,
                "title": "本地定制 agent.js 并运行官方自检",
                "command": "npm start && node check-runtime.mjs http://127.0.0.1:8000",
                "note": "可返回 service_card / microapp_card / product / aweme_video / calling_card 等卡片。严禁将 API Key 或 node_modules 打进 ZIP（ZIP 须 <= 20 MiB 且核心文件在根目录）。",
            },
            {
                "step": 3,
                "title": "上传 ZIP 代码包并发起云端发布（需先有基础分身）",
                "command": "douyin-open-cli high-code-avatar code upload --file ./avatar.zip --yes",
                "note": "拿到新 CodeArtifactURL 后执行 `high-code-avatar publish start`，部署一般需 3–5 分钟，切勿在 DEPLOYING 期间重复上传。",
            },
            {
                "step": 4,
                "title": "轮询部署状态至 DEPLOYED",
                "command": "douyin-open-cli high-code-avatar publish status",
                "note": "必须确认本次版本的 Publish.Status == DEPLOYED 后才可切流。",
            },
            {
                "step": 5,
                "title": "将目标场景热切换到自己写的代码",
                "command": "douyin-open-cli avatar biz runtime update --biz-id format --is-douyin-cli-external-biz-id=true --yes",
                "note": "支持不同场景混用（例如 AI 聊天用自建卡片代码，评论保留官方托管）。切流不关闭原场景。",
            },
        ]
        summary = "自己写代码定制（high-code-avatar 开发者模式）：适合要自定义开场白、知识库及服务卡/商品卡/小程序卡的创作者与商家。"

    return {
        "status": "ok",
        "mode": mode,
        "executed_write": False,
        "summary": summary,
        "safety_rules": [
            "所有写入命令均须本人核对确认后手动执行，脚本绝不自动代签法律协议或切流。",
            "严禁在自建代码 ZIP 中写入任何 API Key、Token 或 node_modules。",
            "不支持通过 CLI 开通群聊，也不支持通过 CLI 替分身主动发私信或发评论。",
        ],
        "steps": steps,
    }


def render_human(subcmd: str, res: dict[str, Any]) -> str:
    if subcmd == "status":
        if res["status"] != "ok":
            return f"# 抖音 AI 分身状态体检\n\n- 状态：`{res['status']}`\n- 说明：{res['message']}\n- 下一步：{res['next_step']}"
        scene_text = (
            "、".join(f"{s['scene']}（{s['runtime']}）" for s in res["activated_scenes"])
            if res["activated_scenes"]
            else "暂未开通任何场景"
        )
        hc = res["custom_agent"]
        return "\n".join(
            [
                f"# 抖音 AI 分身状态体检（CLI v{res['cli_version']}）",
                "",
                f"- **基础分身**：{'已有' if res['has_basic_avatar'] else '尚未创建'}",
                f"- **已开通场景**：{scene_text}",
                f"- **分身音色**：{res['voice_status']}",
                f"- **自建代码定制（high-code-avatar）**：代码包={'已上传' if hc['code_uploaded'] else '未上传'} | 部署状态={hc['deploy_status']}",
                f"- **能力边界**：{res['unsupported_note']}",
                f"- **建议下一步**：{res['next_step']}",
            ]
        )

    lines = [
        f"# 抖音 AI 分身实施路线 · {'官方托管（零代码）' if res['mode'] == 'official' else '自己写代码定制（high-code-avatar 卡片分身）'}",
        "",
        res["summary"],
        "",
    ]
    for st in res["steps"]:
        lines.append(f"### Step {st['step']}. {st['title']}")
        lines.append(f"```sh\n{st['command']}\n```")
        lines.append(f"- {st['note']}\n")
    lines.append("## 安全红线")
    for r in res["safety_rules"]:
        lines.append(f"- {r}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="抖音官方 1.0.6 AI 分身（官方托管 + high-code-avatar 自建卡片分身）助手")
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p_st = sub.add_parser("status", help="只读体检当前账号的 AI 分身、场景与自建代码部署状态")
    p_st.add_argument("--json", action="store_true")

    p_pl = sub.add_parser("plan", help="生成官方托管或自建卡片分身的分步安全实施清单")
    p_pl.add_argument("--mode", choices=["official", "custom-card"], default="official")
    p_pl.add_argument("--json", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    res = run_status() if args.subcommand == "status" else run_plan(args.mode)
    engine.print_output(res, render_human(args.subcommand, res), args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
