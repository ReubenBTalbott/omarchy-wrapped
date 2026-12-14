#!/usr/bin/env python3
"""Shared paths, config/status persistence, and Wrapped key helpers for reuben.wrapped."""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
from pathlib import Path
from typing import Any

PLUGIN_DIR = Path(__file__).resolve().parent.parent

STATE_DIR = Path.home() / ".local" / "state" / "omarchy" / "wrapped"
SKILL_DIR = STATE_DIR / "wrapped-skill"
CONFIG_PATH = STATE_DIR / "config.json"
STATUS_PATH = STATE_DIR / "status.json"
LIMITS_STATE_PATH = STATE_DIR / "limits-state.json"
WORK_DIR = STATE_DIR / "work"

AGENTS_USAGE_DIR = Path.home() / ".local" / "state" / "omarchy" / "agents" / "usage"
AGENT_EXPORT_CONF = Path.home() / ".config" / "agent-usage-export"
WRAPPED_KEYS_DIR = AGENT_EXPORT_CONF / "wrapped"
TRACKER_DIR = AGENT_EXPORT_CONF / "tracker"
TRACKER_LIMITS_PATH = TRACKER_DIR / "limits.jsonl"

WRAPPED_SITE = "https://wrappedbyadam.com"
CODE_RE = re.compile(r"\b(WBA-[A-Z0-9]{4,8}-[A-Z0-9]{4,8})\b", re.IGNORECASE)
KEY_RE = re.compile(r"\b(WBK-[A-HJ-NP-Z2-9]{26})\b", re.IGNORECASE)

DEFAULT_CONFIG: dict[str, Any] = {
    "code": "",
    "mode": "manual",  # "auto" | "manual"
    "refreshDays": 7,
    "machineName": socket.gethostname(),
    "aliasUnrecognized": False,
    "publicModels": [],
    "reviewRunner": "t3",  # "t3" | "omarchy"
    "t3Project": "",
    "notify": True,
}

DEFAULT_STATUS: dict[str, Any] = {
    "syncing": False,
    "reviewLaunching": False,
    "updatingScripts": False,
    "keyed": False,
    "lastSyncAt": "",
    "lastSyncOk": True,
    "lastSyncTrigger": "",
    "lastError": "",
    "lastReviewAt": "",
    "lastReviewRunner": "",
    "lastReviewLink": "",
    "responses": 0,
    "sessions": 0,
    "costUsd": 0.0,
    "dateFrom": "",
    "dateTo": "",
    "topModel": "",
    "topModelShare": 0.0,
    "machinesCount": 1,
    "machinesLabel": "",
    "limitReadingsCount": 0,
    "lastLimitRecordedAt": "",
    "trackedProviders": [],
    "scriptVersion": "",
}


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ensure_dirs() -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    TRACKER_DIR.mkdir(parents=True, exist_ok=True)


def read_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            merged = dict(default)
            merged.update(data)
            return merged
    except (OSError, json.JSONDecodeError):
        pass
    return dict(default)


def write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=False)
            fh.write("\n")
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def load_config() -> dict[str, Any]:
    ensure_dirs()
    cfg = read_json(CONFIG_PATH, DEFAULT_CONFIG)
    if cfg.get("mode") not in ("auto", "manual"):
        cfg["mode"] = "auto"
    if cfg.get("reviewRunner") not in ("t3", "omarchy"):
        cfg["reviewRunner"] = "t3"
    if not isinstance(cfg.get("publicModels"), list):
        cfg["publicModels"] = []
    if not cfg.get("machineName"):
        cfg["machineName"] = socket.gethostname()
    if not CONFIG_PATH.exists():
        write_json_atomic(CONFIG_PATH, cfg)
    return cfg


def save_config(cfg: dict[str, Any]) -> dict[str, Any]:
    ensure_dirs()
    merged = dict(DEFAULT_CONFIG)
    merged.update(cfg)
    # Drop legacy keys from earlier versions cleanly.
    for obsolete in (
        "machines", "role", "listenPort", "peerServerEnabled",
        "hubHost", "hubName", "hubCertSha256", "peerId", "peerToken",
    ):
        merged.pop(obsolete, None)
    if merged.get("mode") not in ("auto", "manual"):
        merged["mode"] = "auto"
    if merged.get("reviewRunner") not in ("t3", "omarchy"):
        merged["reviewRunner"] = "t3"
    write_json_atomic(CONFIG_PATH, merged)
    return merged


def load_status() -> dict[str, Any]:
    ensure_dirs()
    st = read_json(STATUS_PATH, DEFAULT_STATUS)
    if not STATUS_PATH.exists():
        write_json_atomic(STATUS_PATH, st)
    return st


def update_status(**patch: Any) -> dict[str, Any]:
    st = load_status()
    st.update(patch)
    for obsolete in ("peersCount", "peerNames", "pairingCode", "pairingExpiresAt", "remoteStatus"):
        st.pop(obsolete, None)
    write_json_atomic(STATUS_PATH, st)
    return st


def wrapped_key_path(code: str) -> Path:
    return WRAPPED_KEYS_DIR / f"{code.strip().upper()}.key"


def wrapped_salt_path(code: str) -> Path:
    return WRAPPED_KEYS_DIR / f"{code.strip().upper()}.salt"


def has_wrapped_key(code: str) -> bool:
    if not code:
        return False
    kf = wrapped_key_path(code)
    if not kf.is_file():
        return False
    try:
        val = kf.read_text(encoding="utf-8").strip().upper()
        return bool(KEY_RE.fullmatch(val))
    except OSError:
        return False


def parse_wrapped_input(raw: str) -> tuple[str, str]:
    """Extract (WBA code, optional WBK key) from a pasted code, pair, or full Wrapped prompt."""
    text = str(raw or "")
    code_m = CODE_RE.search(text)
    key_m = KEY_RE.search(text)
    code = code_m.group(1).upper() if code_m else ""
    key = key_m.group(1).upper() if key_m else ""
    return code, key


def save_wrapped_key(code: str, key: str) -> Path:
    """Persist Wrapped key and derived salt in wrapped.py's native format (~/.config/agent-usage-export/wrapped/)."""
    clean_code = code.strip().upper()
    clean_key = key.strip().upper()
    if not CODE_RE.fullmatch(clean_code):
        raise ValueError("Invalid Wrapped code (expected WBA-XXXXX-XXXXX)")
    if not KEY_RE.fullmatch(clean_key):
        raise ValueError("Invalid Wrapped key (expected WBK- followed by 26 chars)")

    WRAPPED_KEYS_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(WRAPPED_KEYS_DIR, 0o700)

    salt = hmac.new(clean_key.encode("utf-8"), b"wba:salt", hashlib.sha256).hexdigest()
    for path, val in ((wrapped_key_path(clean_code), clean_key), (wrapped_salt_path(clean_code), salt)):
        path.write_text(val + "\n", encoding="utf-8")
        os.chmod(path, 0o600)
    return wrapped_key_path(clean_code)


def sanitize_plain(text: str, max_len: int = 240) -> str:
    """Strip HTML-like markup, control chars, and excess whitespace for notifications/UI."""
    cleaned = re.sub(r"[<>&]", " ", str(text or ""))
    cleaned = re.sub(r"[\x00-\x1f\x7f]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 1].rstrip() + "…"
    return cleaned


def copy_to_clipboard(text: str) -> bool:
    wl_copy = shutil.which("wl-copy")
    if not wl_copy:
        return False
    try:
        proc = subprocess.Popen(
            [wl_copy],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        assert proc.stdin is not None
        proc.stdin.write(text.encode("utf-8"))
        proc.stdin.close()
        return True
    except Exception:
        return False


def notify(title: str, body: str, urgency: str = "normal") -> None:
    """Send a desktop notification via Omarchy's notification helper when available."""
    title_clean = sanitize_plain(title, 80)
    body_clean = sanitize_plain(body, 220)
    cmd = shutil.which("omarchy-notification-send") or shutil.which("notify-send")
    if not cmd:
        return
    args = [cmd]
    if os.path.basename(cmd) == "notify-send":
        args += ["-u", urgency, "-a", "Wrapped by Adam", title_clean, body_clean]
    else:
        args += ["-u", urgency, title_clean, body_clean]
    try:
        subprocess.run(args, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
    except Exception:
        pass


def count_tracker_lines() -> int:
    if not TRACKER_LIMITS_PATH.exists():
        return 0
    try:
        with TRACKER_LIMITS_PATH.open("r", encoding="utf-8") as fh:
            return sum(1 for line in fh if line.strip())
    except OSError:
        return 0
