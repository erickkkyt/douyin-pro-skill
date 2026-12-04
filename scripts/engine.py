#!/usr/bin/env python3
"""Dual-engine core for douyin-pro-skill.

Combines the official free `douyin-open-cli` (v1.0.6+) with BeatAPI Social Data
(`POST https://api.beatapi.io/v1/social-data/call`) using Python 3 stdlib only.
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
KEYCHAIN_SERVICE = "beatapi-api-key"
KEYCHAIN_ACCOUNT = "beatapi-social-media"
USER_AGENT = "douyin-pro-skill/1.0"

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

# Read-only CLI subcommands allowed for automated execution.
# Write commands (video upload/publish, comment create/reply, avatar mutations)
# are intentionally excluded and guarded against automated execution.
READ_ONLY_CLI_PREFIXES: tuple[tuple[str, ...], ...] = (
    ("auth", "status"),
    ("user", "profile"),
    ("user", "likes"),
    ("user", "favorites"),
    ("user", "mutuals"),
    ("user", "following"),
    ("user", "follower-count"),
    ("video", "list"),
    ("video", "get"),
    ("video", "text"),
    ("video", "parse"),
    ("search", "all"),
    ("search", "video"),
    ("search", "image-text"),
    ("search", "users"),
    ("comment", "list"),
    ("comment", "reply-list"),
    ("history", "video"),
    ("history", "live"),
    ("history", "comment"),
    ("history", "search"),
    ("avatar", "biz", "list"),
    ("avatar", "profile", "get"),
    ("avatar", "voice", "config"),
    ("avatar", "voice", "query"),
    ("high-code-avatar", "get"),
    ("high-code-avatar", "publish", "status"),
)


class EngineError(RuntimeError):
    """Base error for dual-engine operations."""


class WriteGuardError(EngineError):
    """Raised when code attempts to execute a write action automatically."""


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
    """Tracks BeatAPI calls and exact USD cost for transparent reporting."""

    def __init__(self) -> None:
        self.calls: list[APICallRecord] = []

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
    def actions_used(self) -> list[str]:
        return [c.action for c in self.calls]

    def summary_dict(self) -> dict[str, Any]:
        return {
            "total_calls": len(self.calls),
            "total_price_usd": self.total_usd_str,
            "actions": [dataclasses.asdict(c) for c in self.calls],
        }

    def human_summary(self) -> str:
        if not self.calls:
            return "BeatAPI 费用：$0.000（未调用商业 API，本次为 100% 免费运行）"
        action_parts = [f"{c.action} (${c.price_usd})" for c in self.calls]
        return f"BeatAPI 费用：${self.total_usd_str}（{len(self.calls)} 次调用：{', '.join(action_parts)}）"


def resolve_beatapi_key(*, allow_keychain: bool = True, disabled: bool = False) -> tuple[str | None, str]:
    """Resolve BeatAPI key without ever printing it.

    Returns `(key_or_none, source)` where source is one of:
    `disabled`, `env`, `keychain`, `missing`.
    """
    if disabled or os.environ.get("DOUYIN_PRO_DISABLE_BEATAPI", "").strip() in {"1", "true", "yes"}:
        return None, "disabled"
    env_val = os.environ.get("BEATAPI_API_KEY", "").strip()
    if env_val:
        return env_val, "env"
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
        timeout: int = 45,
        disabled: bool = False,
    ) -> None:
        if api_key is not None and not disabled:
            self._api_key: str | None = api_key.strip() or None
            self.key_source = "explicit" if self._api_key else "missing"
        else:
            self._api_key, self.key_source = resolve_beatapi_key(disabled=disabled)
        self.api_base = (api_base or os.environ.get("BEATAPI_API_BASE") or DEFAULT_BEATAPI_BASE).rstrip("/")
        self.tracker = tracker if tracker is not None else CostTracker()
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        return bool(self._api_key)

    def call(self, action: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Call a BeatAPI Social Data action and record its cost."""
        if not self._api_key:
            raise EngineError(
                "BeatAPI key not configured. Set BEATAPI_API_KEY to unlock commercial Douyin data."
            )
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


def resolve_aweme_target(
    *,
    raw_input: str | None = None,
    item_id: str | None = None,
    api: BeatAPIClient | None = None,
) -> dict[str, Any]:
    """Resolve user input (share text, URL, or numeric ID) into structured target."""
    resolved_id = extract_item_id(item_id or "") or extract_item_id(raw_input or "")
    url = extract_url(raw_input or "")
    share_detail: dict[str, Any] | None = None

    if not resolved_id and url and api and api.configured:
        # Prefer web.get_aweme_id if we only need ID, or fetch_one_video_by_share_url
        # to get both ID and full detail in a single call.
        try:
            resp = api.call("douyin.app.v3.fetch_one_video_by_share_url", {"share_url": url})
            share_detail = resp
            aweme = dig_aweme_detail(resp)
            if aweme and aweme.get("aweme_id"):
                resolved_id = str(aweme["aweme_id"])
        except EngineError:
            try:
                id_resp = api.call("douyin.web.get_aweme_id", {"url": url})
                candidate = id_resp.get("data")
                if isinstance(candidate, dict):
                    candidate = candidate.get("aweme_id") or candidate.get("data")
                if candidate and re.fullmatch(r"\d{15,22}", str(candidate)):
                    resolved_id = str(candidate)
            except EngineError:
                pass

    return {
        "item_id": resolved_id,
        "share_url": url,
        "share_detail_response": share_detail,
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
    """Normalize a Douyin video dict into a clean, consistent schema."""
    if not isinstance(aweme, dict):
        return {}
    author = aweme.get("author") if isinstance(aweme.get("author"), dict) else {}
    stats = aweme.get("statistics") if isinstance(aweme.get("statistics"), dict) else {}
    video = aweme.get("video") if isinstance(aweme.get("video"), dict) else {}

    aweme_id = str(aweme.get("aweme_id") or aweme.get("item_id") or "")
    create_ts = aweme.get("create_time")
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

    digg = int(stats.get("digg_count") or aweme.get("digg_count") or 0)
    comment = int(stats.get("comment_count") or aweme.get("comment_count") or 0)
    collect = int(stats.get("collect_count") or aweme.get("collect_count") or 0)
    share = int(stats.get("share_count") or aweme.get("share_count") or 0)
    play = int(stats.get("play_count") or aweme.get("play_count") or 0)

    return {
        "aweme_id": aweme_id,
        "url": f"https://www.douyin.com/video/{aweme_id}" if aweme_id else None,
        "desc": str(aweme.get("desc") or aweme.get("title") or "").strip(),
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
