#!/usr/bin/env python3
"""Trigger a full 7-day LLM privacy-reviewed Wrapped by Adam upload.

Prefers T3 Code (`t3 thread start` on the running server + focusing the window),
and automatically falls back to Omarchy's default coding agent (`omarchy agent prompt`)
if T3 Code isn't running/available or if the user picked `reviewRunner: "omarchy"`.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from common import (
    PLUGIN_DIR,
    SKILL_DIR,
    STATE_DIR,
    ensure_dirs,
    load_config,
    notify,
    sanitize_plain,
    update_status,
    utc_now_iso,
)


def build_prompt(code: str) -> str:
    return (
        f"Run a full Wrapped by Adam update (numbers + 7-day LLM privacy-reviewed session text) "
        f"for code {code}.\n\n"
        f"1. First run the plugin's multi-machine numbers sync so numbers and limit readings are fresh:\n"
        f"   `python3 {PLUGIN_DIR / 'scripts' / 'sync.py'} sync`\n"
        f"2. Then follow {SKILL_DIR / 'FULL.md'} and {SKILL_DIR / 'FULL_REVIEW.md'} strictly using the scripts in {SKILL_DIR}:\n"
        f"   - Run `python3 {SKILL_DIR / 'full_logs.py'} extract --out /tmp/wba-full-review` to extract the last 7 days of session text.\n"
        f"   - Review every chunk carefully for personal info, secrets, credentials, private URLs, and identifying details (use fast parallel subagents if available).\n"
        f"   - Run `python3 {SKILL_DIR / 'full_logs.py'} verify /tmp/wba-full-review` until it prints PASS.\n"
        f"   - Pack and upload with `python3 {SKILL_DIR / 'wrapped.py'} send-full /tmp/wba-full-review --code {code}`.\n"
        f"3. Do not stop to ask before uploading; triggering this from my Omarchy bar widget is my go-ahead. "
        f"Report afterwards what was sent and any redactions made."
    )


def focus_t3_window() -> None:
    hyprctl = shutil.which("hyprctl")
    if not hyprctl:
        return
    try:
        subprocess.run(
            [hyprctl, "dispatch", "focuswindow", "class:com.t3tools.T3Code"],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=3,
        )
    except Exception:
        pass


def ensure_t3_project(t3_bin: str, configured_path: str) -> str:
    target = Path(configured_path).expanduser() if configured_path else (STATE_DIR / "review-workspace")
    if not target.exists():
        target = STATE_DIR / "review-workspace"
        target.mkdir(parents=True, exist_ok=True)
    # Check if T3 already knows this project; if not, register it cleanly.
    check = subprocess.run(
        [t3_bin, "thread", "list", "--project", str(target), "--json"],
        text=True,
        capture_output=True,
        timeout=10,
        check=False,
    )
    if check.returncode == 0:
        return str(target)

    # Try registering the folder as a project.
    add = subprocess.run(
        [t3_bin, "project", "add", "--title", "Wrapped by Adam", str(target)],
        text=True,
        capture_output=True,
        timeout=10,
        check=False,
    )
    if add.returncode == 0:
        return str(target)
    raise RuntimeError(sanitize_plain(check.stderr or add.stderr or "T3 Code server not reachable", 160))


def launch_via_t3(prompt: str, project_path: str, dry_run: bool = False) -> tuple[bool, str, str]:
    t3_bin = shutil.which("t3") or str(Path.home() / ".local" / "bin" / "t3")
    if not os.path.isfile(t3_bin) or not os.access(t3_bin, os.X_OK):
        return False, "", "t3 CLI not found"

    if dry_run:
        return True, "", "dry-run: would start T3 Code thread"

    try:
        proj = ensure_t3_project(t3_bin, project_path)
    except Exception as exc:
        return False, "", str(exc)

    proc = subprocess.run(
        [
            t3_bin,
            "thread",
            "start",
            "--title",
            "Wrapped by Adam — Full 7-day Review",
            "--json",
            proj,
            "-",
        ],
        input=prompt,
        text=True,
        capture_output=True,
        timeout=20,
        check=False,
    )
    if proc.returncode != 0:
        return False, "", sanitize_plain(proc.stderr or proc.stdout or "t3 thread start failed", 160)

    link = ""
    try:
        payload = json.loads(proc.stdout)
        if isinstance(payload, dict):
            link = str(payload.get("link") or "")
    except json.JSONDecodeError:
        pass

    focus_t3_window()
    return True, link, "Started full 7-day review thread in T3 Code"


def launch_via_omarchy(prompt: str, dry_run: bool = False) -> tuple[bool, str]:
    omarchy_bin = shutil.which("omarchy")
    if not omarchy_bin:
        return False, "omarchy CLI not found"

    if dry_run:
        return True, "dry-run: would launch omarchy agent prompt"

    work_cwd = STATE_DIR / "review-workspace"
    work_cwd.mkdir(parents=True, exist_ok=True)
    # `omarchy agent prompt` opens the default coding agent in Omarchy's terminal.
    try:
        subprocess.Popen(
            [omarchy_bin, "agent", "prompt", prompt],
            cwd=str(work_cwd),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return True, "Launched full 7-day review in Omarchy default agent"
    except Exception as exc:
        return False, sanitize_plain(str(exc), 160)


def main() -> int:
    parser = argparse.ArgumentParser(description="Trigger a full 7-day Wrapped by Adam LLM review")
    parser.add_argument("--runner", choices=["t3", "omarchy"], default="")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    ensure_dirs()
    cfg = load_config()
    code = str(cfg.get("code") or "").strip()
    if not code:
        err = "No Wrapped code configured"
        update_status(reviewLaunching=False, lastError=err)
        print(json.dumps({"ok": False, "error": err}))
        return 1

    if not args.dry_run:
        from sync import ensure_skill_scripts
        try:
            ensure_skill_scripts()
        except Exception as exc:
            err = sanitize_plain(str(exc), 200)
            update_status(reviewLaunching=False, lastError=err)
            print(json.dumps({"ok": False, "error": err}))
            return 1

    runner = args.runner or str(cfg.get("reviewRunner") or "t3")
    prompt = build_prompt(code)
    update_status(reviewLaunching=True, lastError="")

    used_runner = runner
    link = ""
    ok = False
    msg = ""

    if runner == "t3":
        ok, link, msg = launch_via_t3(prompt, str(cfg.get("t3Project") or ""), dry_run=args.dry_run)
        if not ok:
            # Automatic fallback to Omarchy's default agent.
            fb_ok, fb_msg = launch_via_omarchy(prompt, dry_run=args.dry_run)
            if fb_ok:
                ok = True
                used_runner = "omarchy"
                msg = f"T3 Code unavailable ({msg}); fell back to Omarchy default agent"
            else:
                msg = f"T3 Code failed ({msg}) and Omarchy fallback failed ({fb_msg})"
    else:
        ok, msg = launch_via_omarchy(prompt, dry_run=args.dry_run)
        used_runner = "omarchy"

    if ok:
        if not args.dry_run:
            update_status(
                reviewLaunching=False,
                lastReviewAt=utc_now_iso(),
                lastReviewRunner=used_runner,
                lastReviewLink=link,
                lastError="",
            )
            if cfg.get("notify", True):
                notify("Wrapped by Adam · Full Review", msg)
        else:
            update_status(reviewLaunching=False)
        print(json.dumps({"ok": True, "runner": used_runner, "link": link, "message": msg}))
        return 0

    err = sanitize_plain(msg, 200)
    update_status(reviewLaunching=False, lastError=err)
    if cfg.get("notify", True) and not args.dry_run:
        notify("Wrapped by Adam · Review failed", err, urgency="critical")
    print(json.dumps({"ok": False, "error": err}))
    return 1


if __name__ == "__main__":
    sys.exit(main())
