#!/usr/bin/env python3
"""Record AI coding agent plan-limit readings from Omarchy's agents usage state.

Zero-polling design: reads ~/.local/state/omarchy/agents/usage/*.json (already
kept up to date by Omarchy's built-in omarchy.agents bar widget) and appends
changed readings to ~/.config/agent-usage-export/tracker/limits.jsonl in the
exact format collect.py's scan_tracker() and verify.py expect.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

from common import (
    AGENTS_USAGE_DIR,
    LIMITS_STATE_PATH,
    TRACKER_LIMITS_PATH,
    count_tracker_lines,
    ensure_dirs,
    read_json,
    update_status,
    utc_now_iso,
    write_json_atomic,
)

# Must match collect.py's LIMIT_PROVIDERS and LIMIT_PLANS.
AGENT_TO_PROVIDER: dict[str, str] = {
    "agy": "antigravity",
    "claude": "claude",
    "codex": "codex",
    "opencode": "opencode",
    "grok": "grok",
    "gemini": "gemini",
    "cursor": "cursor",
    "copilot": "copilot",
    "devin": "devin",
    "zai": "zai",
    "factory": "factory",
    "kiro": "kiro",
    "minimax": "minimax",
    "kimi": "kimi",
    "openrouter": "openrouter",
    "ollama": "ollama",
    "synthetic": "synthetic",
    "qwen": "qwen",
    "deepseek": "deepseek",
    "kilo": "kilo",
    "muse": "other",
}

VALID_PLANS = {
    "free", "plus", "pro", "prolite", "team", "business", "enterprise", "edu",
    "go", "max", "max_5x", "max_20x", "ultra", "premium", "standard", "unknown", "other",
}


def normalize_ts(raw: Any) -> str:
    if not raw:
        return ""
    s = str(raw).strip()
    if not s:
        return ""
    try:
        parsed = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        else:
            parsed = parsed.astimezone(dt.timezone.utc)
        return parsed.strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return ""


def normalize_plan(raw: Any) -> str:
    if not raw:
        return ""
    s = str(raw).strip().lower().replace(" ", "_").replace("-", "_")
    if s in VALID_PLANS:
        return s
    if "max" in s and "20" in s:
        return "max_20x"
    if "max" in s and "5" in s:
        return "max_5x"
    if "pro" in s:
        return "pro"
    if "ultra" in s:
        return "ultra"
    if "plus" in s:
        return "plus"
    if "free" in s:
        return "free"
    if "go" == s or s.endswith("_go"):
        return "go"
    return ""


def normalize_window(agent_id: str, label: str, title: str) -> str:
    text = f"{label} {title}".lower()
    if agent_id == "agy":
        is_3p = any(tok in text for tok in ("claude", "gpt", "3p", "third"))
        is_weekly = any(tok in text for tok in ("week", "7-day", "7 day", "7d"))
        if is_3p:
            return "3p-weekly" if is_weekly else "3p-5h"
        return "gemini-weekly" if is_weekly else "gemini-5h"

    if any(tok in text for tok in ("5-hour", "5 hour", "5h", "rolling", "session")):
        return "five_hour"
    if any(tok in text for tok in ("7-day", "7 day", "7d", "weekly")):
        if "opus" in text:
            return "seven_day_opus"
        if "sonnet" in text:
            return "seven_day_sonnet"
        return "seven_day"
    if "month" in text or "30-day" in text or "30d" in text:
        return "monthly"
    if "day" in text or "daily" in text or "24h" in text:
        return "daily"
    return "other"


def normalize_percent(raw: Any) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return None
    # Omarchy's usage JSON stores 0.0..1.0 fractions; guard if a provider uses 0..100.
    if 0.0 <= val <= 1.0:
        val *= 100.0
    val = max(0.0, min(100.0, val))
    return round(val, 1)


def collect_from_usage_dir(usage_dir: Path) -> tuple[list[dict[str, Any]], list[str]]:
    readings: list[dict[str, Any]] = []
    providers_seen: set[str] = set()
    if not usage_dir.is_dir():
        return readings, []

    for path in sorted(usage_dir.glob("*.json")):
        agent_id = path.stem.lower()
        provider = AGENT_TO_PROVIDER.get(agent_id)
        if not provider:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue

        limits = data.get("limits")
        if not isinstance(limits, list) or not limits:
            continue

        ts = normalize_ts(data.get("updatedAt")) or utc_now_iso()
        plan = normalize_plan(data.get("tierLabel") or data.get("plan"))
        account = str(data.get("accountId") or data.get("account") or "").strip()

        for entry in limits:
            if not isinstance(entry, dict):
                continue
            used_percent = normalize_percent(entry.get("percent"))
            if used_percent is None:
                continue
            window = normalize_window(
                agent_id,
                str(entry.get("label") or ""),
                str(entry.get("title") or ""),
            )
            resets_at = normalize_ts(entry.get("resetsAt"))
            row = {
                "ts": ts,
                "provider": provider,
                "window": window,
                "used_percent": used_percent,
                "resets_at": resets_at,
                "plan": plan,
                "account": account,
                "source": "omarchy-agents",
            }
            readings.append(row)
            providers_seen.add(provider)

    return readings, sorted(providers_seen)


def record_limits(usage_dir: Path = AGENTS_USAGE_DIR, dry_run: bool = False) -> dict[str, Any]:
    ensure_dirs()
    state = read_json(LIMITS_STATE_PATH, {"last": {}})
    last_map = state.get("last")
    if not isinstance(last_map, dict):
        last_map = {}

    readings, providers = collect_from_usage_dir(usage_dir)
    appended: list[dict[str, Any]] = []

    for row in readings:
        key = f"{row['provider']}|{row['window']}|{row['account']}"
        sig = [row["used_percent"], row["resets_at"], row["plan"]]
        if last_map.get(key) == sig:
            continue
        last_map[key] = sig
        appended.append(row)

    if appended and not dry_run:
        TRACKER_LIMITS_PATH.parent.mkdir(parents=True, exist_ok=True)
        with TRACKER_LIMITS_PATH.open("a", encoding="utf-8") as fh:
            for row in appended:
                fh.write(json.dumps(row, separators=(",", ":")) + "\n")
        write_json_atomic(LIMITS_STATE_PATH, {"last": last_map, "updatedAt": utc_now_iso()})

    total = count_tracker_lines()
    if not dry_run:
        patch: dict[str, Any] = {
            "limitReadingsCount": total,
            "trackedProviders": providers,
        }
        if appended:
            patch["lastLimitRecordedAt"] = utc_now_iso()
        update_status(**patch)

    return {
        "scanned": len(readings),
        "appended": len(appended),
        "totalReadings": total,
        "providers": providers,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Record Omarchy agent limit readings for Wrapped by Adam.")
    parser.add_argument("--usage-dir", type=Path, default=AGENTS_USAGE_DIR)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    result = record_limits(usage_dir=args.usage_dir, dry_run=args.dry_run)
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
