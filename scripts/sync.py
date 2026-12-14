#!/usr/bin/env python3
"""Wrapped by Adam sync & settings manager using native WBA/WBK keyed per-machine slots.

Each machine runs independently:
- Records plan-limit changes from Omarchy's agents state into limits.jsonl (stable v1 hook).
- Collects and leak-checks (verify.py PASS) its own local logs using the key-derived salt.
- Uploads via `wrapped.py send --code CODE` (which replaces only this machine's slot on
  wrappedbyadam.com, merges all other linked machines, and updates the combined Wrapped).
- Refreshes combined totals from `GET /api/summary?code=CODE` and checks `wrapped.py rebuild --if-stale`.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import fcntl
import glob
import json
import os
import py_compile
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

from common import (
    SKILL_DIR,
    STATE_DIR,
    WORK_DIR,
    WRAPPED_SITE,
    copy_to_clipboard,
    count_tracker_lines,
    ensure_dirs,
    has_wrapped_key,
    load_config,
    load_status,
    notify,
    parse_wrapped_input,
    sanitize_plain,
    save_config,
    save_wrapped_key,
    update_status,
    utc_now_iso,
    wrapped_salt_path,
)
from record_limits import record_limits

SKILL_ZIP_URL = f"{WRAPPED_SITE}/skill/wrapped-skill.zip"
MAX_ZIP_BYTES = 5 * 1024 * 1024
MAX_EXTRACTED_BYTES = 20 * 1024 * 1024
MAX_SUMMARY_BYTES = 4 * 1024 * 1024
REQUIRED_SKILL_FILES = (
    "collect.py",
    "collect_more.py",
    "verify.py",
    "wrapped.py",
    "limits_value.py",
    "full_logs.py",
    "pricing.json",
)


def run_cmd(cmd: list[str], cwd: Path | None = None, timeout: int = 300) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def export_root(base: Path) -> Path:
    sub = base / "export"
    if (sub / "manifest.json").exists():
        return sub
    return base


def verify_export(export_dir: Path) -> tuple[bool, str]:
    proc = run_cmd([sys.executable, str(SKILL_DIR / "verify.py"), str(export_dir)], timeout=120)
    out = (proc.stdout or "") + "\n" + (proc.stderr or "")
    passed = proc.returncode == 0 and "PASS" in proc.stdout
    return passed, out.strip()


def convert_local_muse(out_jsonl: Path) -> int:
    """Convert local Muse Code session logs (if present) into collect.py --extra-events JSONL."""
    base = Path.home() / ".local" / "share" / "muse" / "sessions"
    if not base.is_dir():
        return 0
    count = 0
    with out_jsonl.open("w", encoding="utf-8") as out:
        for path_str in sorted(glob.glob(str(base / "**" / "*.jsonl"), recursive=True)):
            rel = os.path.relpath(path_str, str(base))
            parts = rel.split(os.sep)
            if "approval-review" in parts:
                continue
            sid = parts[-2] if len(parts) >= 2 else Path(path_str).stem
            agent = "main" if len(parts) == 5 and parts[-1] == "session.jsonl" else "sub"
            try:
                with open(path_str, "r", encoding="utf-8", errors="replace") as fh:
                    for idx, line in enumerate(fh):
                        if "model_completed" not in line:
                            continue
                        try:
                            o = json.loads(line)
                        except Exception:
                            continue
                        payload = o.get("payload")
                        if not isinstance(payload, dict):
                            continue
                        ev = payload.get("event")
                        if not isinstance(ev, dict) or ev.get("kind") != "model_completed":
                            continue
                        model = ev.get("model")
                        if not model or not isinstance(model, str):
                            continue
                        usage = ev.get("usage")
                        if not isinstance(usage, dict):
                            continue
                        rec = o.get("recorded_at")
                        if not isinstance(rec, (int, float)) or rec <= 0:
                            continue
                        ts = dt.datetime.fromtimestamp(rec / 1_000_000.0, tz=dt.timezone.utc).strftime(
                            "%Y-%m-%dT%H:%M:%SZ"
                        )
                        raw_in = int(usage.get("input_tokens") or 0)
                        cache_r = int(usage.get("cache_read_tokens") or usage.get("cached_tokens") or 0)
                        cache_w = int(usage.get("cache_write_tokens") or 0)
                        uncached = max(0, raw_in - cache_r - cache_w)
                        out_tok = int(usage.get("output_tokens") or 0)
                        reas = int(usage.get("reasoning_tokens") or 0)
                        dur_ms = ev.get("duration_ms")
                        wait_s = (
                            round(float(dur_ms) / 1000.0, 1)
                            if isinstance(dur_ms, (int, float)) and dur_ms > 0
                            else None
                        )
                        ev_id = str(o.get("id") or f"{sid}:{idx}")
                        row: dict[str, Any] = {
                            "id": f"muse:{ev_id}",
                            "ts": ts,
                            "harness": "muse",
                            "session": f"muse:{sid}",
                            "agent": agent,
                            "model": model.strip(),
                            "input": uncached,
                            "cache_read": cache_r,
                            "cache_write": cache_w,
                            "output": out_tok,
                            "reasoning": reas,
                            "stop": str(ev.get("finish_reason") or "")[:32],
                            "client": "muse",
                        }
                        if wait_s is not None:
                            row["wait_s"] = wait_s
                        out.write(json.dumps(row, separators=(",", ":")) + "\n")
                        count += 1
            except OSError:
                continue
    return count


def skill_scripts_present() -> bool:
    return all((SKILL_DIR / name).is_file() for name in REQUIRED_SKILL_FILES)


def ensure_skill_scripts() -> None:
    if skill_scripts_present():
        return
    rc = do_update_scripts()
    if rc != 0 or not skill_scripts_present():
        raise RuntimeError("Could not download wrapped-skill scripts from wrappedbyadam.com")


def collect_local(out_dir: Path, cfg: dict[str, Any]) -> Path:
    ensure_skill_scripts()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    muse_jsonl = out_dir / "muse-extra.jsonl"
    muse_count = convert_local_muse(muse_jsonl)

    code = str(cfg.get("code") or "").strip()
    salt_file = wrapped_salt_path(code) if code else None

    cmd = [
        sys.executable,
        str(SKILL_DIR / "collect.py"),
        "--out",
        str(out_dir),
        "--no-cache",
    ]
    if salt_file and salt_file.is_file():
        cmd.extend(["--salt-file", str(salt_file)])
    if bool(cfg.get("aliasUnrecognized", False)):
        cmd.append("--alias-unrecognized")
        for pub in cfg.get("publicModels") or []:
            pub_str = str(pub).strip()
            if pub_str:
                cmd.extend(["--public-model", pub_str])
    if muse_count > 0:
        cmd.extend(["--extra-events", str(muse_jsonl)])

    proc = run_cmd(cmd, timeout=300)
    if proc.returncode != 0:
        raise RuntimeError(f"Local collect failed: {sanitize_plain(proc.stderr or proc.stdout, 180)}")
    exp = export_root(out_dir)
    if not (exp / "manifest.json").exists():
        raise RuntimeError("Local collect produced no manifest.json")
    return exp


def parse_wrapped_summary_dict(data: dict[str, Any]) -> dict[str, Any]:
    """Extract normalized display metrics from Wrapped by Adam's summary JSON."""
    year = data.get("year") if isinstance(data.get("year"), dict) else {}
    all_time = data.get("all_time") if isinstance(data.get("all_time"), dict) else {}
    window = data.get("window") if isinstance(data.get("window"), dict) else {}
    primary = year or window

    responses = int(primary.get("events") or all_time.get("events") or 0)
    sessions = int(primary.get("sessions") or 0)
    cost = round(float(primary.get("cost") if primary.get("cost") is not None else (all_time.get("cost") or 0)), 2)
    machines = max(1, int(primary.get("machines") or 1))
    date_from = str(primary.get("start") or all_time.get("first") or "")[:10]
    date_to = str(primary.get("end") or all_time.get("last") or "")[:10]

    top_model = ""
    top_share = 0.0
    by_model = primary.get("by_model")
    by_model_effort = primary.get("by_model_effort")
    model_totals: dict[str, int] = {}
    if isinstance(by_model_effort, list) and by_model_effort:
        for m in by_model_effort:
            if isinstance(m, dict) and m.get("model") and str(m["model"]).lower() != "other":
                name = str(m["model"])
                model_totals[name] = model_totals.get(name, 0) + int(m.get("events") or 0)
    if not model_totals and isinstance(by_model, list):
        for m in by_model:
            if isinstance(m, dict) and m.get("model") and str(m["model"]).lower() != "other":
                name = str(m["model"])
                model_totals[name] = model_totals.get(name, 0) + int(m.get("events") or 0)
    if model_totals:
        best_m, best_n = max(model_totals.items(), key=lambda kv: kv[1])
        top_model = sanitize_plain(best_m, 48)
        if responses > 0:
            top_share = round(100.0 * best_n / responses, 1)

    return {
        "responses": responses,
        "sessions": sessions,
        "costUsd": cost,
        "machinesCount": machines,
        "dateFrom": date_from,
        "dateTo": date_to,
        "topModel": top_model,
        "topModelShare": top_share,
    }


def fetch_remote_summary(code: str) -> dict[str, Any] | None:
    """Fetch the latest merged summary from GET /api/summary?code=CODE."""
    if not code:
        return None
    url = f"{WRAPPED_SITE}/api/summary?code={urllib.parse.quote(code)}"
    req = urllib.request.Request(url, headers={"User-Agent": "omarchy-reuben-wrapped/1.1"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            if getattr(resp, "status", 200) != 200:
                return None
            raw = resp.read(MAX_SUMMARY_BYTES + 1)
            if len(raw) > MAX_SUMMARY_BYTES:
                return None
            data = json.loads(raw.decode("utf-8"))
            if isinstance(data, dict) and (data.get("year") or data.get("all_time") or data.get("window")):
                return parse_wrapped_summary_dict(data)
    except Exception:
        return None
    return None


def extract_local_stats(export_dir: Path) -> dict[str, Any]:
    """Read key stats from local wrapped-summary.json, manifest.json, and daily.csv."""
    summary_path = export_dir / "wrapped-summary.json"
    if not summary_path.exists():
        summary_path = export_dir.parent / "wrapped-summary.json"
    if summary_path.exists():
        try:
            data = json.loads(summary_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and (data.get("year") or data.get("all_time") or data.get("window")):
                return parse_wrapped_summary_dict(data)
        except Exception:
            pass

    stats: dict[str, Any] = {
        "responses": 0,
        "sessions": 0,
        "costUsd": 0.0,
        "machinesCount": 1,
        "dateFrom": "",
        "dateTo": "",
        "topModel": "",
        "topModelShare": 0.0,
    }
    manifest_path = export_dir / "manifest.json"
    if manifest_path.exists():
        try:
            m = json.loads(manifest_path.read_text(encoding="utf-8"))
            counts = m.get("counts") if isinstance(m.get("counts"), dict) else {}
            stats["responses"] = int(counts.get("events") or 0)
            stats["sessions"] = int(counts.get("sessions") or 0)
            stats["dateFrom"] = str(m.get("first_event") or "")[:10]
            stats["dateTo"] = str(m.get("last_event") or "")[:10]
        except Exception:
            pass

    if (export_dir / "daily.csv").exists():
        try:
            total_cost = 0.0
            total_resp = 0
            model_counts: dict[str, int] = {}
            with (export_dir / "daily.csv").open("r", encoding="utf-8", newline="") as fh:
                for row in csv.DictReader(fh):
                    total_cost += float(row.get("cost_usd") or 0)
                    r = int(row.get("responses") or row.get("events") or 0)
                    total_resp += r
                    mdl = row.get("model") or ""
                    if mdl:
                        model_counts[mdl] = model_counts.get(mdl, 0) + r
            if total_cost > 0:
                stats["costUsd"] = round(total_cost, 2)
            if stats["responses"] == 0 and total_resp > 0:
                stats["responses"] = total_resp
            if model_counts and total_resp > 0:
                best_m, best_n = max(model_counts.items(), key=lambda kv: kv[1])
                stats["topModel"] = sanitize_plain(best_m, 48)
                stats["topModelShare"] = round(100.0 * best_n / total_resp, 1)
        except Exception:
            pass
    return stats


def format_machines_label(count: int, keyed: bool) -> str:
    noun = "machine" if count == 1 else "machines"
    if keyed:
        return f"{count} {noun} · linked"
    return f"{count} {noun}"


def do_sync(dry_run: bool = False, trigger: str = "manual") -> int:
    ensure_dirs()
    lock_path = STATE_DIR / "sync.lock"
    with lock_path.open("w", encoding="utf-8") as lock_fh:
        try:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({"ok": False, "error": "Sync already running"}))
            return 1

        cfg = load_config()
        code = str(cfg.get("code") or "").strip()
        if not code:
            err = "No Wrapped code configured. Set your WBA-… code and WBK-… key in the widget."
            update_status(syncing=False, lastSyncOk=False, lastError=err)
            print(json.dumps({"ok": False, "error": err}))
            return 1

        keyed = has_wrapped_key(code)
        update_status(syncing=True, keyed=keyed, lastError="")
        try:
            # 1. Flush any latest Omarchy agent limit readings into limits.jsonl first.
            record_limits()

            # 2. Collect this machine's logs using key-derived salt (when keyed).
            WORK_DIR.mkdir(parents=True, exist_ok=True)
            local_dir = WORK_DIR / "local"
            local_export = collect_local(local_dir, cfg)

            # 3. Strictly gate behind verify.py PASS.
            passed, verify_out = verify_export(local_export)
            if not passed:
                raise RuntimeError(f"verify.py did not pass: {sanitize_plain(verify_out, 180)}")

            # 4. Upload via wrapped.py send (uses native per-machine slot + merge when keyed!).
            if not dry_run:
                send_cmd = [
                    sys.executable,
                    str(SKILL_DIR / "wrapped.py"),
                    "send",
                    str(local_export),
                    "--code",
                    code,
                ]
                machine_name = str(cfg.get("machineName") or "").strip()
                if machine_name:
                    send_cmd.extend(["--name", machine_name])
                uproc = run_cmd(send_cmd, cwd=local_dir, timeout=300)
                if uproc.returncode != 0:
                    raise RuntimeError(f"Upload failed: {sanitize_plain(uproc.stderr or uproc.stdout, 180)}")
            else:
                sproc = run_cmd(
                    [sys.executable, str(SKILL_DIR / "wrapped.py"), "summary", str(local_export)],
                    cwd=local_dir,
                    timeout=120,
                )
                if sproc.returncode != 0:
                    raise RuntimeError(f"Summary failed: {sanitize_plain(sproc.stderr or sproc.stdout, 180)}")

            # 5. Pull merged totals from /api/summary (after live upload) or local summary (dry-run).
            stats = None if dry_run else fetch_remote_summary(code)
            if stats is None:
                stats = extract_local_stats(local_export)

            machines_count = int(stats.get("machinesCount") or 1)
            machines_label = format_machines_label(machines_count, keyed)

            now_iso = utc_now_iso()
            st = update_status(
                syncing=False,
                keyed=keyed,
                lastSyncAt=now_iso if not dry_run else load_status().get("lastSyncAt", ""),
                lastSyncOk=True,
                lastSyncTrigger=trigger,
                lastError="",
                responses=stats["responses"],
                sessions=stats["sessions"],
                costUsd=stats["costUsd"],
                dateFrom=stats["dateFrom"],
                dateTo=stats["dateTo"],
                topModel=stats["topModel"],
                topModelShare=stats["topModelShare"],
                machinesCount=machines_count,
                machinesLabel=machines_label,
                limitReadingsCount=count_tracker_lines(),
            )
            if cfg.get("notify", True) and not dry_run:
                notify(
                    "Wrapped by Adam synced",
                    f"{stats['responses']:,} responses · {stats['sessions']:,} sessions · ${stats['costUsd']:.2f} ({machines_label})",
                )
            print(json.dumps({"ok": True, "dryRun": dry_run, "keyed": keyed, "status": st}))
            return 0
        except Exception as exc:
            err_msg = sanitize_plain(str(exc), 200)
            update_status(syncing=False, keyed=keyed, lastSyncOk=False, lastError=err_msg)
            if cfg.get("notify", True) and not dry_run:
                notify("Wrapped by Adam sync failed", err_msg, urgency="critical")
            print(json.dumps({"ok": False, "error": err_msg}))
            return 1


def do_refresh_summary() -> int:
    """Lightweight background check: rebuild --if-stale (if keyed) + pull merged /api/summary."""
    ensure_dirs()
    cfg = load_config()
    code = str(cfg.get("code") or "").strip()
    if not code:
        print(json.dumps({"ok": False, "error": "No Wrapped code configured"}))
        return 1

    keyed = has_wrapped_key(code)
    rebuilt = False
    if keyed and skill_scripts_present():
        rebuild_dir = WORK_DIR / "rebuild"
        rebuild_dir.mkdir(parents=True, exist_ok=True)
        rproc = run_cmd(
            [
                sys.executable,
                str(SKILL_DIR / "wrapped.py"),
                "rebuild",
                "--code",
                code,
                "--if-stale",
                "-o",
                str(rebuild_dir),
            ],
            cwd=WORK_DIR,
            timeout=240,
        )
        rebuilt = rproc.returncode == 0 and bool(rproc.stdout.strip())

    stats = fetch_remote_summary(code)
    if stats:
        machines_count = int(stats.get("machinesCount") or 1)
        st = update_status(
            keyed=keyed,
            responses=stats["responses"],
            sessions=stats["sessions"],
            costUsd=stats["costUsd"],
            dateFrom=stats["dateFrom"],
            dateTo=stats["dateTo"],
            topModel=stats["topModel"],
            topModelShare=stats["topModelShare"],
            machinesCount=machines_count,
            machinesLabel=format_machines_label(machines_count, keyed),
            limitReadingsCount=count_tracker_lines(),
        )
        print(json.dumps({"ok": True, "rebuilt": rebuilt, "keyed": keyed, "status": st}))
        return 0

    update_status(keyed=keyed, limitReadingsCount=count_tracker_lines())
    print(json.dumps({"ok": True, "rebuilt": rebuilt, "keyed": keyed, "summaryUpdated": False}))
    return 0


def do_configure(raw_input: str, machine_name: str = "") -> int:
    """Configure WBA code + optional WBK key from a pasted code, pair, or full site prompt."""
    ensure_dirs()
    cfg = load_config()
    code, key = parse_wrapped_input(raw_input)
    if not code:
        # Allow pasting just a WBK key for the currently configured code.
        if key and cfg.get("code"):
            code = str(cfg["code"]).strip().upper()
        else:
            err = "Could not find a WBA-… code (or WBK-… key) in that text."
            update_status(lastError=err)
            print(json.dumps({"ok": False, "error": err}))
            return 1

    cfg["code"] = code
    if machine_name.strip():
        cfg["machineName"] = sanitize_plain(machine_name, 40)
    save_config(cfg)

    if key:
        save_wrapped_key(code, key)

    keyed = has_wrapped_key(code)
    update_status(keyed=keyed, lastError="", lastSyncOk=True)
    # Refresh summary from the site if this code already has data.
    do_refresh_summary()
    if cfg.get("notify", True):
        mode_desc = "multi-machine key saved" if keyed else "code saved (legacy single-slot)"
        notify("Wrapped by Adam configured", f"{code} ({mode_desc})")
    return 0


def do_copy_link() -> int:
    """Copy a 'Link another machine' prompt (or code + key) to clipboard."""
    cfg = load_config()
    code = str(cfg.get("code") or "").strip()
    if not code or not has_wrapped_key(code):
        err = "No WBK-… key saved for this code yet. Paste a new keyed code from wrappedbyadam.com."
        update_status(lastError=err)
        print(json.dumps({"ok": False, "error": err}))
        return 1

    ensure_skill_scripts()
    proc = run_cmd([sys.executable, str(SKILL_DIR / "wrapped.py"), "link", "--code", code], timeout=20)
    if proc.returncode != 0 or not proc.stdout.strip():
        err = sanitize_plain(proc.stderr or "Could not generate link prompt", 180)
        update_status(lastError=err)
        print(json.dumps({"ok": False, "error": err}))
        return 1

    text = proc.stdout.strip()
    copied = copy_to_clipboard(text)
    if cfg.get("notify", True):
        msg = "Copied link prompt (code + key) to clipboard." if copied else "Generated link prompt."
        notify("Wrapped by Adam · Link Machine", msg)
    print(json.dumps({"ok": True, "copied": copied, "code": code}))
    return 0


def do_update_scripts() -> int:
    ensure_dirs()
    cfg = load_config()
    update_status(updatingScripts=True, lastError="")
    try:
        with tempfile.TemporaryDirectory(prefix="wba-skill-update-") as tmp_str:
            tmp = Path(tmp_str)
            zip_path = tmp / "wrapped-skill.zip"
            req = urllib.request.Request(
                SKILL_ZIP_URL,
                headers={"User-Agent": "omarchy-reuben-wrapped/1.1"},
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                if getattr(resp, "status", 200) != 200:
                    raise RuntimeError(f"HTTP {resp.status} downloading wrapped-skill.zip")
                raw_bytes = resp.read(MAX_ZIP_BYTES + 1)
                if len(raw_bytes) > MAX_ZIP_BYTES:
                    raise RuntimeError("Archive exceeds 5 MB safety limit")
                zip_path.write_bytes(raw_bytes)

            extract_dir = tmp / "extracted"
            extract_dir.mkdir()
            with zipfile.ZipFile(zip_path) as zf:
                total_uncompressed = 0
                for member in zf.infolist():
                    total_uncompressed += max(0, int(member.file_size))
                    if total_uncompressed > MAX_EXTRACTED_BYTES:
                        raise RuntimeError("Extracted archive exceeds 20 MB safety limit")
                    dest = (extract_dir / member.filename).resolve()
                    if not str(dest).startswith(str(extract_dir.resolve())):
                        raise RuntimeError("Unsafe path in archive")
                zf.extractall(extract_dir)

            src_root = extract_dir / "wrapped-skill"
            if not src_root.is_dir():
                src_root = extract_dir

            for req_file in REQUIRED_SKILL_FILES:
                candidate = src_root / req_file
                if not candidate.is_file():
                    raise RuntimeError(f"Archive missing {req_file}")
                if req_file.endswith(".py"):
                    py_compile.compile(str(candidate), doraise=True)
                elif req_file.endswith(".json"):
                    json.loads(candidate.read_text(encoding="utf-8"))

            SKILL_DIR.mkdir(parents=True, exist_ok=True)
            for item in src_root.iterdir():
                if item.is_file() and not item.is_symlink():
                    shutil.copy2(item, SKILL_DIR / item.name)

        update_status(updatingScripts=False, lastError="")
        if cfg.get("notify", True):
            notify("Wrapped by Adam", "Updated bundled wrapped-skill scripts.")
        print(json.dumps({"ok": True}))
        return 0
    except Exception as exc:
        err_msg = sanitize_plain(str(exc), 200)
        update_status(updatingScripts=False, lastError=err_msg)
        if cfg.get("notify", True):
            notify("Wrapped by Adam update failed", err_msg, urgency="critical")
        print(json.dumps({"ok": False, "error": err_msg}))
        return 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Wrapped by Adam Omarchy plugin helper")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_sync = sub.add_parser("sync")
    p_sync.add_argument("--dry-run", action="store_true")
    p_sync.add_argument("--auto", action="store_true")

    sub.add_parser("refresh-summary")

    p_cfg = sub.add_parser("configure")
    p_cfg.add_argument("text")
    p_cfg.add_argument("--name", default="")

    sub.add_parser("copy-link")

    p_mode = sub.add_parser("set-mode")
    p_mode.add_argument("mode", choices=["auto", "manual"])

    p_runner = sub.add_parser("set-runner")
    p_runner.add_argument("runner", choices=["t3", "omarchy"])

    sub.add_parser("update-scripts")
    sub.add_parser("status")

    args = parser.parse_args()
    if args.cmd == "sync":
        return do_sync(dry_run=args.dry_run, trigger="auto" if args.auto else "manual")
    if args.cmd == "refresh-summary":
        return do_refresh_summary()
    if args.cmd == "configure":
        return do_configure(args.text, args.name)
    if args.cmd == "copy-link":
        return do_copy_link()
    if args.cmd == "set-mode":
        cfg = load_config()
        cfg["mode"] = args.mode
        save_config(cfg)
        print(json.dumps({"ok": True, "mode": cfg["mode"]}))
        return 0
    if args.cmd == "set-runner":
        cfg = load_config()
        cfg["reviewRunner"] = args.runner
        save_config(cfg)
        print(json.dumps({"ok": True, "reviewRunner": cfg["reviewRunner"]}))
        return 0
    if args.cmd == "update-scripts":
        return do_update_scripts()
    if args.cmd == "status":
        cfg = load_config()
        st = load_status()
        st["keyed"] = has_wrapped_key(str(cfg.get("code") or ""))
        print(json.dumps({"config": cfg, "status": st}))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
