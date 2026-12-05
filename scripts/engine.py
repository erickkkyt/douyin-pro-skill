#!/usr/bin/env python3
"""Dual-engine core for douyin-pro-skill.

Combines the official free `douyin-open-cli` (v1.0.12+ personal read-only base)
with BeatAPI Social Data (`POST https://api.beatapi.io/v1/social-data/call`,
317 commercial Douyin endpoints) using Python 3 stdlib only.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
from decimal import Decimal, InvalidOperation
import json
import mimetypes
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlparse
from urllib.request import Request, urlopen
import uuid


DEFAULT_BEATAPI_BASE = "https://api.beatapi.io"
BEATAPI_SIGNUP_URL = "https://beatapi.io"
KEYCHAIN_SERVICE = "beatapi-api-key"
KEYCHAIN_ACCOUNT = "beatapi-social-media"
USER_AGENT = "douyin-pro-skill/1.0"
SHORT_URL_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
)
DEFAULT_MAX_USD = Decimal("0.20")
BEATAPI_BIND_HINT = (
    '前往 https://beatapi.io 获取 API Key，并运行 `python3 "$SKILL_DIR/scripts/doctor.py" --bind-key` 一键永久绑定。'
)

# Conservative per-action USD estimates used for pre-call budget circuit breaking.
ACTION_ESTIMATED_USD: dict[str, Decimal] = {
    "douyin.app.v3.fetch_video_high_quality_play_url": Decimal("0.015"),
    "douyin.xingtu_v2.get_item_play_count": Decimal("0.006"),
    "douyin.xingtu_v2.multi_get_item_stats": Decimal("0.010"),
    "douyin.search.fetch_video_search_v1": Decimal("0.030"),
    "douyin.search.fetch_video_search_v2": Decimal("0.030"),
    "douyin.search.fetch_image_search_v3": Decimal("0.030"),
    "douyin.search.fetch_user_search": Decimal("0.010"),
    "douyin.search.fetch_search_suggest": Decimal("0.030"),
    "douyin.app.v3.fetch_video_comments": Decimal("0.003"),
    "douyin.app.v3.fetch_video_comment_replies": Decimal("0.003"),
    "douyin.billboard.fetch_hot_comment_word_list": Decimal("0.003"),
}
DEFAULT_ESTIMATED_ACTION_USD = Decimal("0.003")

URL_RE = re.compile(r"https?://[^\s<>\"'，。；：！？】）]+")
VIDEO_ID_PATTERNS = [
    re.compile(r"/video/(\d{15,22})"),
    re.compile(r"/note/(\d{15,22})"),
    re.compile(r"[?&](?:modal_id|aweme_id|item_id)=(\d{15,22})"),
    re.compile(r"^\s*(\d{15,22})\s*$"),
]
SEC_UID_PATTERNS = [
    re.compile(r"/user/([A-Za-z0-9_-]{20,})"),
    re.compile(r"[?&]sec_uid=([A-Za-z0-9_-]{20,})"),
    re.compile(r"^\s*(MS4wLjAB[A-Za-z0-9_-]{10,})\s*$"),
]

# Read-only CLI subcommands that still exist in official douyin-open-cli v1.0.12+.
# Official v1.0.10-1.0.12 removed search, comment, history, avatar, high-code-avatar,
# video get/upload/publish, and user profile/likes.
READ_ONLY_CLI_PREFIXES: tuple[tuple[str, ...], ...] = (
    ("auth", "status"),
    ("user", "favorites"),
    ("video", "list"),
    ("video", "text"),
    ("video", "parse"),
)


class EngineError(RuntimeError):
    """Base error for dual-engine operations."""


class WriteGuardError(EngineError):
    """Raised when code attempts to execute a write action automatically."""


class BudgetLimitError(EngineError):
    """Raised when a single run hits its configured BeatAPI USD budget limit."""

    def __init__(self, message: str, *, max_usd: str, spent_usd: str, action: str) -> None:
        super().__init__(message)
        self.max_usd = max_usd
        self.spent_usd = spent_usd
        self.action = action


def resolve_max_usd(explicit: float | int | str | Decimal | None = None) -> Decimal | None:
    """Resolve per-run USD budget limit. Returns None when unlimited (<= 0)."""
    raw: Any = explicit
    if raw is None:
        env_val = os.environ.get("DOUYIN_PRO_MAX_USD", "").strip()
        raw = env_val if env_val else DEFAULT_MAX_USD
    try:
        dec = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        return DEFAULT_MAX_USD
    if dec <= 0:
        return None
    return dec


@dataclasses.dataclass
class APICallRecord:
    action: str
    status: str
    http_status: int
    price_usd: str
    request_id: str | None = None
    duration_ms: int = 0
    error: str | None = None


class CostTracker:
    """Tracks BeatAPI calls, exact USD cost, and enforces per-run budget limits."""

    def __init__(self, max_usd: float | int | str | Decimal | None = None) -> None:
        self.calls: list[APICallRecord] = []
        self.max_usd: Decimal | None = resolve_max_usd(max_usd)
        self.budget_tripped: bool = False
        self.budget_message: str | None = None

    def record(
        self,
        *,
        action: str,
        status: str,
        http_status: int,
        price_usd: Any = None,
        request_id: str | None = None,
        duration_ms: int = 0,
        error: str | None = None,
    ) -> APICallRecord:
        normalized_price = self._normalize_price(price_usd)
        entry = APICallRecord(
            action=action,
            status=status,
            http_status=http_status,
            price_usd=normalized_price,
            request_id=request_id,
            duration_ms=duration_ms,
            error=error,
        )
        self.calls.append(entry)
        return entry

    @staticmethod
    def _normalize_price(value: Any) -> str:
        if value is None or value == "":
            return "0"
        try:
            dec = Decimal(str(value).strip())
            if dec < 0:
                dec = Decimal("0")
            # Keep clean representation without scientific notation.
            text = format(dec.normalize(), "f")
            return "0" if text in {"-0", "0.0", ""} else text
        except (InvalidOperation, ValueError):
            return "0"

    @property
    def total_usd(self) -> Decimal:
        total = Decimal("0")
        for item in self.calls:
            try:
                total += Decimal(item.price_usd)
            except InvalidOperation:
                continue
        return total

    @property
    def total_usd_str(self) -> str:
        val = self.total_usd
        if val == 0:
            return "0.000"
        text = format(val, ".6f").rstrip("0").rstrip(".")
        if "." in text and len(text.split(".", 1)[1]) < 3:
            text = format(val, ".3f")
        elif "." not in text:
            text = f"{text}.000"
        return text

    @property
    def max_usd_str(self) -> str | None:
        if self.max_usd is None:
            return None
        return format(self.max_usd, ".2f") if self.max_usd >= Decimal("0.01") else format(self.max_usd, ".3f")

    def check_budget(self, action: str) -> None:
        """Raise BudgetLimitError before calling an action if budget would be exceeded."""
        if self.max_usd is None:
            return
        est = ACTION_ESTIMATED_USD.get(action, DEFAULT_ESTIMATED_ACTION_USD)
        if self.total_usd >= self.max_usd or (self.total_usd + est > self.max_usd):
            self.budget_tripped = True
            msg = (
                f"已触发单次预算安全熔断（上限 ${self.max_usd_str}，当前已消耗 ${self.total_usd_str}），"
                "如需更大批量请显式加 `--max-usd <金额>`。"
            )
            self.budget_message = msg
            raise BudgetLimitError(
                msg,
                max_usd=self.max_usd_str or "",
                spent_usd=self.total_usd_str,
                action=action,
            )

    @property
    def actions_used(self) -> list[str]:
        return [c.action for c in self.calls]

    def summary_dict(self) -> dict[str, Any]:
        return {
            "total_calls": len(self.calls),
            "total_price_usd": self.total_usd_str,
            "max_usd": self.max_usd_str,
            "budget_tripped": self.budget_tripped,
            "actions": [dataclasses.asdict(c) for c in self.calls],
        }

    def human_summary(self) -> str:
        budget_note = f" | 预算上限：${self.max_usd_str}" if self.max_usd_str else " | 预算上限：不限"
        if not self.calls:
            return f"BeatAPI 费用：$0.000（未调用商业 API，本次为 100% 免费运行）"
        action_parts = [f"{c.action} (${c.price_usd})" for c in self.calls]
        return f"BeatAPI 费用：${self.total_usd_str}（{len(self.calls)} 次调用：{', '.join(action_parts)}）{budget_note}"


def default_key_file() -> Path:
    return Path.home() / ".config" / "douyin-pro-skill" / "beatapi_key"


def resolve_beatapi_key(
    *,
    allow_keychain: bool = True,
    disabled: bool = False,
    key_file: Path | None = None,
) -> tuple[str | None, str]:
    """Resolve BeatAPI key without ever printing it.

    Order: BEATAPI_API_KEY env -> ~/.config/douyin-pro-skill/beatapi_key -> macOS Keychain.
    Returns `(key_or_none, source)` where source is one of:
    `disabled`, `env`, `file`, `keychain`, `missing`.
    """
    if disabled or os.environ.get("DOUYIN_PRO_DISABLE_BEATAPI", "").strip() in {"1", "true", "yes"}:
        return None, "disabled"
    env_val = os.environ.get("BEATAPI_API_KEY", "").strip()
    if env_val:
        return env_val, "env"
    cfg_path = key_file if key_file is not None else default_key_file()
    if cfg_path.is_file():
        try:
            file_val = cfg_path.read_text(encoding="utf-8", errors="ignore").strip()
            if file_val:
                return file_val, "file"
        except OSError:
            pass
    if allow_keychain and sys.platform == "darwin" and shutil.which("security"):
        result = subprocess.run(
            [
                "security",
                "find-generic-password",
                "-a",
                KEYCHAIN_ACCOUNT,
                "-s",
                KEYCHAIN_SERVICE,
                "-w",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip(), "keychain"
    return None, "missing"


def save_beatapi_key(
    api_key: str,
    *,
    storage: str = "auto",
    key_file: Path | None = None,
) -> dict[str, Any]:
    """Persist BeatAPI key securely (never returning or printing the raw key)."""
    cleaned = (api_key or "").strip()
    if not cleaned:
        raise EngineError("BeatAPI Key 不能为空。")

    use_keychain = (
        storage == "keychain"
        or (storage == "auto" and key_file is None and sys.platform == "darwin" and bool(shutil.which("security")))
    )
    if use_keychain:
        if sys.platform != "darwin" or not shutil.which("security"):
            raise EngineError("当前系统不支持 macOS Keychain，请改用 `--storage file`。")
        proc = subprocess.run(
            [
                "security",
                "add-generic-password",
                "-U",
                "-a",
                KEYCHAIN_ACCOUNT,
                "-s",
                KEYCHAIN_SERVICE,
                "-w",
                cleaned,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise EngineError(f"写入 macOS Keychain 失败：{proc.stderr.strip() or 'unknown error'}")
        return {
            "saved": True,
            "storage": "keychain",
            "location": f"macOS Keychain (service={KEYCHAIN_SERVICE}, account={KEYCHAIN_ACCOUNT})",
        }

    cfg_path = key_file if key_file is not None else default_key_file()
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(cfg_path.parent, 0o700)
    except OSError:
        pass
    cfg_path.write_text(cleaned + "\n", encoding="utf-8")
    try:
        os.chmod(cfg_path, 0o600)
    except OSError:
        pass
    return {
        "saved": True,
        "storage": "file",
        "location": str(cfg_path),
    }


def clear_beatapi_key(*, storage: str = "all", key_file: Path | None = None) -> dict[str, Any]:
    """Remove persisted BeatAPI key from local file and/or macOS Keychain."""
    removed: list[str] = []
    if storage in {"all", "file"}:
        cfg_path = key_file if key_file is not None else default_key_file()
        if cfg_path.is_file():
            cfg_path.unlink()
            removed.append(f"file:{cfg_path}")
    if storage in {"all", "keychain"} and sys.platform == "darwin" and shutil.which("security"):
        proc = subprocess.run(
            [
                "security",
                "delete-generic-password",
                "-a",
                KEYCHAIN_ACCOUNT,
                "-s",
                KEYCHAIN_SERVICE,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            removed.append(f"keychain:{KEYCHAIN_SERVICE}/{KEYCHAIN_ACCOUNT}")
    return {"cleared": bool(removed), "removed": removed}


def check_beatapi_auth(
    *,
    api_key: str | None = None,
    api_base: str | None = None,
    timeout: int = 15,
    key_file: Path | None = None,
) -> dict[str, Any]:
    """Zero-cost BeatAPI connectivity & auth check via GET /v1/usage (never echoes key)."""
    if api_key is not None:
        resolved_key = api_key.strip() or None
        source = "input" if resolved_key else "missing"
    else:
        resolved_key, source = resolve_beatapi_key(key_file=key_file)

    base = (api_base or os.environ.get("BEATAPI_API_BASE") or DEFAULT_BEATAPI_BASE).rstrip("/")
    if not resolved_key:
        return {
            "authenticated": False,
            "http_status": 0,
            "key_source": source,
            "endpoint": f"{base}/v1/usage",
            "message": f"未检测到 BeatAPI Key。{BEATAPI_BIND_HINT}",
        }

    endpoint = f"{base}/v1/usage"
    req = Request(
        endpoint,
        headers={
            "Authorization": f"Bearer {resolved_key}",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
        method="GET",
    )
    http_status = 0
    body: Any = {}
    try:
        with urlopen(req, timeout=timeout) as resp:
            http_status = resp.status
            raw = resp.read().decode("utf-8", errors="replace")
            body = json.loads(raw) if raw else {}
    except HTTPError as exc:
        http_status = exc.code
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            body = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            body = {"error": {"message": raw[:300]}}
    except URLError as exc:
        return {
            "authenticated": False,
            "http_status": 0,
            "key_source": source,
            "endpoint": endpoint,
            "message": f"网络无法连接 BeatAPI：{exc.reason}",
        }

    ok = (
        200 <= http_status < 300
        and not (isinstance(body, dict) and body.get("error"))
        and not (isinstance(body, dict) and str(body.get("status", "")).lower() in {"failed", "error"})
    )
    if ok:
        return {
            "authenticated": True,
            "http_status": http_status,
            "key_source": source,
            "endpoint": endpoint,
            "message": "BeatAPI Key 校验通过（0 成本连通验证成功）。",
        }
    return {
        "authenticated": False,
        "http_status": http_status,
        "key_source": source,
        "endpoint": endpoint,
        "message": f"BeatAPI Key 校验失败 (HTTP {http_status})：{safe_error_message(body, '鉴权未通过')}",
    }


def safe_error_message(body: Any, fallback: str = "BeatAPI request failed") -> str:
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            msg = err.get("message") or err.get("code") or err.get("type")
            if msg:
                return str(msg)[:400]
        elif err:
            return str(err)[:400]
        msg = body.get("message") or body.get("detail") or body.get("status")
        if msg:
            return str(msg)[:400]
    return fallback


class BeatAPIClient:
    """Zero-dependency client for BeatAPI Social Data."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        api_base: str | None = None,
        tracker: CostTracker | None = None,
        max_usd: float | int | str | Decimal | None = None,
        timeout: int = 45,
        disabled: bool = False,
    ) -> None:
        if api_key is not None and not disabled:
            self._api_key: str | None = api_key.strip() or None
            self.key_source = "explicit" if self._api_key else "missing"
        else:
            self._api_key, self.key_source = resolve_beatapi_key(disabled=disabled)
        self.api_base = (api_base or os.environ.get("BEATAPI_API_BASE") or DEFAULT_BEATAPI_BASE).rstrip("/")
        if tracker is not None:
            self.tracker = tracker
            if max_usd is not None:
                self.tracker.max_usd = resolve_max_usd(max_usd)
        else:
            self.tracker = CostTracker(max_usd=max_usd)
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        return bool(self._api_key)

    def call(self, action: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Call a BeatAPI Social Data action and record its cost."""
        if not self._api_key:
            raise EngineError(
                f"BeatAPI key not configured. {BEATAPI_BIND_HINT}"
            )
        self.tracker.check_budget(action)
        endpoint = f"{self.api_base}/v1/social-data/call"
        payload = {"action": action, "params": params or {}}
        req = Request(
            endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Idempotency-Key": str(uuid.uuid4()),
                "User-Agent": USER_AGENT,
            },
            method="POST",
        )
        started = time.monotonic()
        http_status = 0
        body: Any = {}
        try:
            with urlopen(req, timeout=self.timeout) as resp:
                http_status = resp.status
                raw = resp.read().decode("utf-8", errors="replace")
                body = json.loads(raw) if raw else {}
        except HTTPError as exc:
            http_status = exc.code
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                body = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                body = {"error": {"message": raw[:500]}}
        except URLError as exc:
            duration_ms = int((time.monotonic() - started) * 1000)
            self.tracker.record(
                action=action,
                status="network_error",
                http_status=0,
                price_usd="0",
                duration_ms=duration_ms,
                error=str(exc.reason),
            )
            raise EngineError(f"Network error contacting BeatAPI: {exc.reason}") from exc

        duration_ms = int((time.monotonic() - started) * 1000)
        usage = body.get("usage") if isinstance(body, dict) else None
        price_usd = usage.get("price_usd") if isinstance(usage, dict) else None
        request_id = body.get("request_id") if isinstance(body, dict) else None

        failed = (
            http_status >= 400
            or not isinstance(body, dict)
            or bool(body.get("error"))
            or str(body.get("status", "")).lower() in {"failed", "error", "cancelled"}
        )
        if failed:
            err_msg = safe_error_message(body, fallback=f"HTTP {http_status}")
            self.tracker.record(
                action=action,
                status="failed",
                http_status=http_status,
                price_usd=price_usd,
                request_id=request_id,
                duration_ms=duration_ms,
                error=err_msg,
            )
            raise EngineError(f"BeatAPI {action} failed (HTTP {http_status}): {err_msg}")

        self.tracker.record(
            action=action,
            status=str(body.get("status") or "succeeded"),
            http_status=http_status,
            price_usd=price_usd,
            request_id=request_id,
            duration_ms=duration_ms,
        )
        return body


class DouyinCLIClient:
    """Safe wrapper around the official `douyin-open-cli` (read-only execution)."""

    def __init__(self, binary: str | None = None, timeout: int = 30) -> None:
        self.binary = binary or self.find_binary()
        self.timeout = timeout

    @staticmethod
    def find_binary() -> str | None:
        env_bin = os.environ.get("DOUYIN_OPEN_CLI_BIN", "").strip()
        if env_bin and Path(env_bin).is_file():
            return env_bin
        found = shutil.which("douyin-open-cli")
        if found:
            return found
        fallback = Path.home() / ".local" / "bin" / "douyin-open-cli"
        if fallback.is_file():
            return str(fallback)
        local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
        if local_appdata:
            win_env_bin = Path(local_appdata) / "douyin-open-cli" / "bin" / "douyin-open-cli.exe"
            if win_env_bin.is_file():
                return str(win_env_bin)
        win_home_bin = Path.home() / "AppData" / "Local" / "douyin-open-cli" / "bin" / "douyin-open-cli.exe"
        if win_home_bin.is_file():
            return str(win_home_bin)
        return None

    @property
    def available(self) -> bool:
        return bool(self.binary)

    def version(self) -> str | None:
        if not self.binary:
            return None
        proc = subprocess.run(
            [self.binary, "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        output = (proc.stdout or proc.stderr or "").strip()
        match = re.search(r"(\d+\.\d+\.\d+)", output)
        return match.group(1) if match else (output or None)

    @staticmethod
    def is_read_only_command(args: list[str]) -> bool:
        if not args:
            return False
        if "--yes" in args:
            return False
        tokens = tuple(a for a in args if not a.startswith("-"))
        for prefix in READ_ONLY_CLI_PREFIXES:
            if tokens[: len(prefix)] == prefix:
                return True
        return False

    def run_readonly(self, args: list[str]) -> dict[str, Any]:
        """Run a verified read-only `douyin-open-cli` command and parse JSON."""
        if not self.binary:
            return {"ok": False, "error": {"code": "CLI_NOT_INSTALLED", "message": "douyin-open-cli not found"}}
        if not self.is_read_only_command(args):
            raise WriteGuardError(
                f"Blocked non-read-only CLI command: {' '.join(args)}. "
                "Write commands must be reviewed and executed explicitly by the user."
            )
        cmd = [self.binary, *args]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=self.timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": {"code": "CLI_TIMEOUT", "message": f"Command timed out after {self.timeout}s"}}

        stdout = (proc.stdout or "").strip()
        stderr = (proc.stderr or "").strip()
        if stdout:
            try:
                parsed = json.loads(stdout)
                if isinstance(parsed, dict):
                    return parsed
                return {"ok": proc.returncode == 0, "data": parsed}
            except json.JSONDecodeError:
                return {
                    "ok": proc.returncode == 0,
                    "raw_stdout": stdout[:2000],
                    "raw_stderr": stderr[:1000],
                }
        return {
            "ok": False,
            "error": {
                "code": f"EXIT_{proc.returncode}",
                "message": stderr[:1000] or "CLI returned empty output",
            },
        }

    def auth_status(self) -> dict[str, Any]:
        if not self.binary:
            return {
                "installed": False,
                "binary": None,
                "version": None,
                "logged_in": False,
                "credential_status": "not_installed",
                "missing_scopes": [],
            }
        ver = self.version()
        res = self.run_readonly(["auth", "status"])
        data = res.get("data") if isinstance(res.get("data"), dict) else {}
        return {
            "installed": True,
            "binary": self.binary,
            "version": ver,
            "logged_in": bool(data.get("logged_in")),
            "credential_status": data.get("credential_status") or ("ok" if data.get("logged_in") else "unknown"),
            "reauthorization_required": bool(data.get("reauthorization_required")),
            "reauthorization_reason": data.get("reauthorization_reason"),
            "missing_scopes_count": len(data.get("missing_scopes") or []),
            "missing_scopes": data.get("missing_scopes") or [],
            "raw_ok": bool(res.get("ok")),
        }


# ---------------------------------------------------------------------------
# Link, ID, and payload helpers
# ---------------------------------------------------------------------------


def extract_url(text: str) -> str | None:
    if not text:
        return None
    match = URL_RE.search(text)
    if not match:
        return None
    return match.group(0).rstrip(".,;:!?，。；：！？)]}》」'\"")


def extract_item_id(text: str) -> str | None:
    if not text:
        return None
    cleaned = text.strip()
    for pattern in VIDEO_ID_PATTERNS:
        match = pattern.search(cleaned)
        if match:
            return match.group(1)
    url = extract_url(cleaned)
    if url:
        qs = parse_qs(urlparse(url).query)
        for key in ("modal_id", "aweme_id", "item_id"):
            vals = qs.get(key)
            if vals and re.fullmatch(r"\d{15,22}", vals[0]):
                return vals[0]
    return None


def extract_sec_uid(text: str) -> str | None:
    if not text:
        return None
    cleaned = text.strip()
    for pattern in SEC_UID_PATTERNS:
        match = pattern.search(cleaned)
        if match:
            return match.group(1)
    return None


def is_short_douyin_url(url: str | None) -> bool:
    if not url:
        return False
    host = (urlparse(url).hostname or "").lower()
    return host in {"v.douyin.com", "iesdouyin.com"} or host.endswith(".douyin.com")


def resolve_short_url_local(url: str, *, timeout: int = 8) -> dict[str, Any]:
    """Follow HTTP 302 redirects locally (zero API cost) to extract item_id or sec_uid."""
    if not url or not url.startswith(("http://", "https://")):
        return {"ok": False, "final_url": None, "item_id": None, "sec_uid": None, "error": "invalid_url"}

    req = Request(
        url,
        headers={
            "User-Agent": SHORT_URL_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        },
        method="GET",
    )
    final_url: str | None = None
    error: str | None = None
    try:
        with urlopen(req, timeout=timeout) as resp:
            final_url = resp.geturl()
    except HTTPError as exc:
        final_url = exc.headers.get("Location") or exc.geturl()
        error = f"HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001 — graceful silent fallback on any network/TLS error
        error = str(exc)

    item_id = extract_item_id(final_url or "")
    sec_uid = extract_sec_uid(final_url or "")
    return {
        "ok": bool(item_id or sec_uid),
        "final_url": final_url,
        "item_id": item_id,
        "sec_uid": sec_uid,
        "error": error,
    }


def resolve_aweme_target(
    *,
    raw_input: str | None = None,
    item_id: str | None = None,
    api: BeatAPIClient | None = None,
) -> dict[str, Any]:
    """Resolve user input (share text, URL, or numeric ID) into structured target.

    Always attempts free local 302 redirect resolution before any paid BeatAPI call.
    """
    resolved_id = extract_item_id(item_id or "") or extract_item_id(raw_input or "")
    url = extract_url(raw_input or "")
    share_detail: dict[str, Any] | None = None
    resolved_via = "direct" if resolved_id else None
    final_url: str | None = None

    # Step 1: Free local 302 redirect resolution
    if not resolved_id and url:
        local_res = resolve_short_url_local(url)
        final_url = local_res.get("final_url")
        if local_res.get("item_id"):
            resolved_id = str(local_res["item_id"])
            resolved_via = "local_302"

    # Step 2: Paid BeatAPI fallback only if local 302 did not yield item_id
    if not resolved_id and url and api and api.configured:
        try:
            resp = api.call("douyin.app.v3.fetch_one_video_by_share_url", {"share_url": url})
            share_detail = resp
            aweme = dig_aweme_detail(resp)
            if aweme and aweme.get("aweme_id"):
                resolved_id = str(aweme["aweme_id"])
                resolved_via = "beatapi_share_url"
        except BudgetLimitError:
            raise
        except EngineError:
            try:
                id_resp = api.call("douyin.web.get_aweme_id", {"url": url})
                candidate = id_resp.get("data")
                if isinstance(candidate, dict):
                    candidate = candidate.get("aweme_id") or candidate.get("data")
                if candidate and re.fullmatch(r"\d{15,22}", str(candidate)):
                    resolved_id = str(candidate)
                    resolved_via = "beatapi_web_id"
            except BudgetLimitError:
                raise
            except EngineError:
                pass

    return {
        "item_id": resolved_id,
        "share_url": url,
        "final_url": final_url,
        "resolved_via": resolved_via,
        "share_detail_response": share_detail,
    }


def resolve_sec_uid_target(
    *,
    sec_uid: str | None = None,
    profile_url: str | None = None,
    api: BeatAPIClient | None = None,
) -> dict[str, Any]:
    """Resolve sec_uid from direct ID or share URL (free local 302 first, BeatAPI fallback)."""
    resolved_sec = extract_sec_uid(sec_uid or "") or extract_sec_uid(profile_url or "")
    url = extract_url(profile_url or "") or (profile_url if (profile_url or "").startswith(("http://", "https://")) else None)
    resolved_via = "direct" if resolved_sec else None
    final_url: str | None = None

    if not resolved_sec and url:
        local_res = resolve_short_url_local(url)
        final_url = local_res.get("final_url")
        if local_res.get("sec_uid"):
            resolved_sec = str(local_res["sec_uid"])
            resolved_via = "local_302"

    if not resolved_sec and url and api and api.configured:
        sec_resp = api.call("douyin.web.get_sec_user_id", {"url": url})
        val = sec_resp.get("data")
        if isinstance(val, dict):
            val = val.get("sec_user_id") or val.get("sec_uid") or val.get("data")
        if isinstance(val, str) and val.strip():
            resolved_sec = val.strip()
            resolved_via = "beatapi_web_sec_uid"

    return {
        "sec_uid": resolved_sec,
        "profile_url": url,
        "final_url": final_url,
        "resolved_via": resolved_via,
    }


def dig_aweme_detail(payload: Any) -> dict[str, Any]:
    """Extract the core aweme_detail dict from various BeatAPI/CLI response shapes."""
    if not isinstance(payload, dict):
        return {}
    if "aweme_id" in payload and ("desc" in payload or "statistics" in payload or "author" in payload):
        return payload
    data = payload.get("data")
    if isinstance(data, dict):
        if isinstance(data.get("aweme_detail"), dict):
            return data["aweme_detail"]
        inner = data.get("data")
        if isinstance(inner, dict):
            if isinstance(inner.get("aweme_detail"), dict):
                return inner["aweme_detail"]
            if "aweme_id" in inner:
                return inner
        if isinstance(data.get("aweme_list"), list) and data["aweme_list"]:
            first = data["aweme_list"][0]
            if isinstance(first, dict):
                return first
        if "aweme_id" in data:
            return data
    return {}


def normalize_aweme(aweme: dict[str, Any]) -> dict[str, Any]:
    """Normalize a Douyin video dict into a clean, consistent schema.

    Supports both BeatAPI `aweme_detail` dicts and official `douyin-open-cli v1.0.12`
    nested `ItemInfo.BaseInfo` + `ShareInfo` dicts (`video list` / `user favorites`).
    """
    if not isinstance(aweme, dict):
        return {}
    item_info = aweme.get("ItemInfo") if isinstance(aweme.get("ItemInfo"), dict) else {}
    base_info = item_info.get("BaseInfo") if isinstance(item_info.get("BaseInfo"), dict) else {}
    share_info = item_info.get("ShareInfo") if isinstance(item_info.get("ShareInfo"), dict) else {}

    author = aweme.get("author") if isinstance(aweme.get("author"), dict) else {}
    stats = aweme.get("statistics") if isinstance(aweme.get("statistics"), dict) else {}
    video = aweme.get("video") if isinstance(aweme.get("video"), dict) else {}

    aweme_id = str(
        aweme.get("aweme_id")
        or aweme.get("item_id")
        or base_info.get("Id")
        or base_info.get("GroupId")
        or ""
    )
    create_ts = aweme.get("create_time") or base_info.get("CreateTime")
    create_time_iso = None
    if isinstance(create_ts, (int, float)) and create_ts > 0:
        if create_ts > 10_000_000_000:
            create_ts = create_ts / 1000.0
        create_time_iso = dt.datetime.fromtimestamp(create_ts, tz=dt.timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")

    duration_ms = aweme.get("duration") or video.get("duration") or 0
    duration_sec = round(duration_ms / 1000.0, 1) if isinstance(duration_ms, (int, float)) and duration_ms > 1000 else duration_ms

    hashtags: list[str] = []
    for extra in aweme.get("text_extra") or []:
        if isinstance(extra, dict) and extra.get("hashtag_name"):
            tag = str(extra["hashtag_name"]).strip()
            if tag and tag not in hashtags:
                hashtags.append(tag)

    raw_desc = str(
        aweme.get("desc")
        or aweme.get("title")
        or base_info.get("Desc")
        or base_info.get("ItemTitle")
        or base_info.get("Caption")
        or ""
    ).strip()
    if not hashtags and "#" in raw_desc:
        for tag in re.findall(r"#([^\s#]+)", raw_desc):
            if tag and tag not in hashtags:
                hashtags.append(tag)

    digg = int(stats.get("digg_count") or aweme.get("digg_count") or 0)
    comment = int(stats.get("comment_count") or aweme.get("comment_count") or 0)
    collect = int(stats.get("collect_count") or aweme.get("collect_count") or 0)
    share = int(stats.get("share_count") or aweme.get("share_count") or 0)
    play = int(stats.get("play_count") or aweme.get("play_count") or 0)

    canonical_url = f"https://www.douyin.com/video/{aweme_id}" if aweme_id else None
    share_url = str(share_info.get("Url") or "").strip() or None

    return {
        "aweme_id": aweme_id,
        "url": canonical_url or share_url,
        "share_url": share_url,
        "desc": raw_desc,
        "author_nickname": str(author.get("nickname") or aweme.get("nick_name") or "").strip(),
        "author_sec_uid": str(author.get("sec_uid") or "").strip() or None,
        "author_follower_count": author.get("follower_count"),
        "create_time": create_time_iso,
        "duration_sec": duration_sec,
        "hashtags": hashtags,
        "digg_count": digg,
        "comment_count": comment,
        "collect_count": collect,
        "share_count": share,
        "play_count": play,
    }


def extract_cli_video_items(resp: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """Extract normalized video items and all ItemIds from CLI v1.0.12 `video list` / `user favorites`."""
    outer = resp.get("data") if isinstance(resp.get("data"), dict) else {}
    inner = outer.get("data") if isinstance(outer.get("data"), dict) else outer

    raw_items: list[Any] = []
    for key in ("AwemeList", "Items", "List", "list", "VideoList", "aweme_list"):
        candidate = inner.get(key)
        if isinstance(candidate, list) and candidate:
            raw_items = candidate
            break

    videos: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        norm = normalize_aweme(item)
        if norm.get("aweme_id"):
            seen_ids.add(norm["aweme_id"])
        videos.append(norm)

    item_ids: list[str] = []
    raw_ids = inner.get("ItemIds")
    if isinstance(raw_ids, list):
        for rid in raw_ids:
            sid = str(rid).strip()
            if sid and sid not in item_ids:
                item_ids.append(sid)
                if sid not in seen_ids:
                    seen_ids.add(sid)
                    videos.append(
                        {
                            "aweme_id": sid,
                            "url": f"https://www.douyin.com/video/{sid}",
                            "share_url": None,
                            "desc": "",
                            "author_nickname": "",
                            "author_sec_uid": None,
                            "author_follower_count": None,
                            "create_time": None,
                            "duration_sec": 0,
                            "hashtags": [],
                            "digg_count": 0,
                            "comment_count": 0,
                            "collect_count": 0,
                            "share_count": 0,
                            "play_count": 0,
                        }
                    )
    for v in videos:
        if v.get("aweme_id") and v["aweme_id"] not in item_ids:
            item_ids.append(v["aweme_id"])
    return videos, item_ids


def to_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return None


def to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(str(value).strip().rstrip("%"))
    except (TypeError, ValueError):
        return None


def extract_xingtu_stats(payload: dict[str, Any]) -> dict[str, Any]:
    """Extract normalized play count & interact_rate from xingtu_v2 response."""
    data = payload.get("data") if isinstance(payload, dict) else {}
    if not isinstance(data, dict):
        return {}
    item = data.get("item") if isinstance(data.get("item"), dict) else data
    stats = item.get("stats") if isinstance(item.get("stats"), dict) else item
    if not isinstance(stats, dict):
        return {}
    return {
        "watch_cnt": to_int(stats.get("watch_cnt")),
        "like_cnt": to_int(stats.get("like_cnt")),
        "comment_cnt": to_int(stats.get("comment_cnt")),
        "favorite_cnt": to_int(stats.get("favorite_cnt")),
        "share_cnt": to_int(stats.get("share_cnt")),
        "interact_rate": to_float(stats.get("interact_rate")),
        "title": item.get("title"),
        "duration": to_float(item.get("duration")),
        "create_time": item.get("create_time"),
        "url": item.get("url"),
    }


# ---------------------------------------------------------------------------
# Media download, ffprobe, and optional local whisper transcription
# ---------------------------------------------------------------------------


def download_file(url: str, dest_stem: Path, timeout: int = 120) -> Path:
    dest_stem.parent.mkdir(parents=True, exist_ok=True)
    req = Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "*/*"})
    try:
        with urlopen(req, timeout=timeout) as resp:
            content_type = resp.headers.get_content_type()
            suffix = Path(urlparse(url.split("?", 1)[0]).path).suffix.lower()
            if not suffix or len(suffix) > 6:
                suffix = mimetypes.guess_extension(content_type) or ".mp4"
            if suffix in {".bin", ".octet-stream", ""}:
                suffix = ".mp4"
            final = dest_stem if dest_stem.suffix.lower() == suffix else dest_stem.with_suffix(suffix)
            with final.open("wb") as fh:
                shutil.copyfileobj(resp, fh)
            return final
    except (HTTPError, URLError) as exc:
        raise EngineError(f"Download failed: {exc}") from exc


def probe_video(path: Path) -> dict[str, Any]:
    """Probe local video metadata via ffprobe (returns dict without failing if unavailable)."""
    info: dict[str, Any] = {
        "exists": path.is_file(),
        "size_bytes": path.stat().st_size if path.is_file() else 0,
        "size_mb": round(path.stat().st_size / (1024 * 1024), 2) if path.is_file() else 0.0,
        "ffprobe_available": bool(shutil.which("ffprobe")),
        "valid_video": False,
    }
    if not info["exists"] or not info["ffprobe_available"]:
        return info
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return info
    try:
        parsed = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return info
    fmt = parsed.get("format") or {}
    streams = parsed.get("streams") or []
    vstream = next((s for s in streams if s.get("codec_type") == "video"), None)
    astream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = float(fmt.get("duration") or 0)
    info.update(
        {
            "valid_video": bool(vstream and duration > 0),
            "duration_sec": round(duration, 2),
            "bit_rate_kbps": round(int(fmt.get("bit_rate") or 0) / 1000.0, 1) if fmt.get("bit_rate") else None,
            "video_codec": vstream.get("codec_name") if vstream else None,
            "width": vstream.get("width") if vstream else None,
            "height": vstream.get("height") if vstream else None,
            "audio_codec": astream.get("codec_name") if astream else None,
        }
    )
    return info


def find_whisper_model() -> str | None:
    env_model = os.environ.get("WHISPER_MODEL", "").strip()
    if env_model and Path(env_model).is_file():
        return env_model
    candidates = [
        Path.home() / ".local/share/whisper-models/ggml-base.bin",
        Path.home() / ".local/share/whisper-models/ggml-small.bin",
        Path.home() / ".local/share/whisper-models/ggml-medium.bin",
    ]
    for c in candidates:
        if c.is_file():
            return str(c)
    return None


def transcribe_video_local(video_path: Path, output_prefix: Path) -> dict[str, Any]:
    """Fallback local transcription using ffmpeg + whisper-cli."""
    ffmpeg = shutil.which("ffmpeg")
    whisper = shutil.which("whisper-cli")
    model = find_whisper_model()
    if not ffmpeg or not whisper or not model:
        missing = [
            name
            for name, ok in (("ffmpeg", ffmpeg), ("whisper-cli", whisper), ("WHISPER_MODEL", model))
            if not ok
        ]
        return {
            "ok": False,
            "reason": f"Missing local transcription dependencies: {', '.join(missing)}",
        }
    output_prefix.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="douyin-pro-") as tmp:
        wav = Path(tmp) / "audio.wav"
        res_ff = subprocess.run(
            [ffmpeg, "-y", "-i", str(video_path), "-vn", "-ac", "1", "-ar", "16000", str(wav)],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if res_ff.returncode != 0:
            return {"ok": False, "reason": "ffmpeg failed to extract audio"}
        res_wh = subprocess.run(
            [whisper, "-m", model, "-l", "zh", "-f", str(wav), "-otxt", "-osrt", "-of", str(output_prefix)],
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
        if res_wh.returncode != 0:
            return {"ok": False, "reason": "whisper-cli transcription failed"}
    txt_path = output_prefix.with_suffix(".txt")
    srt_path = output_prefix.with_suffix(".srt")
    text = txt_path.read_text(encoding="utf-8", errors="replace").strip() if txt_path.is_file() else ""
    return {
        "ok": bool(text),
        "text": text,
        "txt_path": str(txt_path) if txt_path.is_file() else None,
        "srt_path": str(srt_path) if srt_path.is_file() else None,
    }


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------


def format_count(value: Any) -> str:
    if value is None:
        return "-"
    try:
        num = float(value)
    except (TypeError, ValueError):
        return str(value)
    if num >= 100_000_000:
        return f"{num / 100_000_000:.2f}亿"
    if num >= 10_000:
        return f"{num / 10_000:.1f}万"
    return f"{int(num):,}"


def format_percent(value: Any, *, already_percent: bool = False, is_ratio: bool = False) -> str:
    if value is None:
        return "-"
    try:
        num = float(value)
    except (TypeError, ValueError):
        return str(value)
    if is_ratio:
        num *= 100.0
    elif not already_percent and num <= 1.0:
        num *= 100.0
    return f"{num:.2f}%"


def print_output(payload: dict[str, Any], human_text: str, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(human_text)
