#!/usr/bin/env python3
"""Regression tests for reuben.wrapped plugin safety, limits, and native WBA/WBK keyed sync."""

from __future__ import annotations

import hashlib
import hmac
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common
import record_limits
import sync
import trigger_full_review


class MarkupSafetyTests(unittest.TestCase):
    def test_sanitize_plain_strips_html_and_tracker_img(self) -> None:
        raw = '<img src="https://example.invalid/tracker"> <b>Err</b> &amp; \x00\x1b[31mboom'
        out = common.sanitize_plain(raw)
        self.assertNotIn("<", out)
        self.assertNotIn(">", out)
        self.assertNotIn("&", out)
        self.assertNotIn("\x00", out)
        self.assertNotIn("\x1b", out)

    def test_sanitize_plain_bounds_length(self) -> None:
        out = common.sanitize_plain("a" * 500, max_len=60)
        self.assertLessEqual(len(out), 60)
        self.assertTrue(out.endswith("…"))

    def test_qml_plain_text_and_sanitize_present(self) -> None:
        plugin_dir = Path(__file__).resolve().parent.parent
        bar_qml = (plugin_dir / "BarWidget.qml").read_text(encoding="utf-8")
        self.assertNotIn("\n  Text {", bar_qml)
        self.assertNotIn("\n      Text {", bar_qml)
        self.assertIn("PlainText {", bar_qml)
        self.assertIn("sanitizeMarkup", bar_qml)
        plain_qml = (plugin_dir / "PlainText.qml").read_text(encoding="utf-8")
        self.assertIn("textFormat: Text.PlainText", plain_qml)

    def test_zero_ssh_and_no_local_server(self) -> None:
        scripts_dir = Path(__file__).resolve().parent
        self.assertFalse((scripts_dir / "peer_server.py").exists())
        self.assertFalse((scripts_dir / "pairing.py").exists())
        for py in scripts_dir.glob("*.py"):
            if py.name == "test_plugin.py":
                continue
            src = py.read_text(encoding="utf-8")
            self.assertNotIn("BatchMode=yes", src)
            self.assertNotIn('"ssh"', src)


class KeyAndSummaryTests(unittest.TestCase):
    def test_parse_wrapped_input_formats(self) -> None:
        sample_key = "WBK-ABCDEFGHJKLMNPQRSTUVWXYZ23"
        # Full pasted site prompt
        prompt = f"Add this machine to my Wrapped by Adam. My code is WBA-TEST1-23456 and my key is {sample_key}."
        self.assertEqual(common.parse_wrapped_input(prompt), ("WBA-TEST1-23456", sample_key))
        # Lowercase code + key pair
        self.assertEqual(common.parse_wrapped_input(f"wba-ab123-cd456 {sample_key.lower()}"), ("WBA-AB123-CD456", sample_key))
        # Code only
        self.assertEqual(common.parse_wrapped_input("WBA-TEST1-23456"), ("WBA-TEST1-23456", ""))
        # Garbage
        self.assertEqual(common.parse_wrapped_input("hello world"), ("", ""))

    def test_save_wrapped_key_matches_wrapped_py_salt(self) -> None:
        sample_key = "WBK-ABCDEFGHJKLMNPQRSTUVWXYZ23"
        expected_salt = hmac.new(sample_key.encode(), b"wba:salt", hashlib.sha256).hexdigest()
        with tempfile.TemporaryDirectory() as td:
            keys_dir = Path(td) / "wrapped"
            with mock.patch.object(common, "WRAPPED_KEYS_DIR", keys_dir):
                common.save_wrapped_key("WBA-TEST1-23456", sample_key)
                self.assertTrue(common.has_wrapped_key("WBA-TEST1-23456"))
                self.assertEqual((keys_dir / "WBA-TEST1-23456.key").read_text().strip(), sample_key)
                self.assertEqual((keys_dir / "WBA-TEST1-23456.salt").read_text().strip(), expected_salt)
                self.assertEqual((keys_dir / "WBA-TEST1-23456.key").stat().st_mode & 0o777, 0o600)

    def test_parse_wrapped_summary_dict_and_markup(self) -> None:
        summary = {
            "all_time": {"first": "2026-09-10", "last": "2026-12-14", "events": 6500, "cost": 170.5},
            "year": {
                "start": "2026-09-10",
                "end": "2026-12-14",
                "events": 6500,
                "sessions": 660,
                "machines": 2,
                "cost": 170.5,
                "by_model": [
                    {"model": "claude-opus-5-5", "events": 1200},
                    {"model": "<b>gemini-4-neon</b>", "events": 3100},
                ],
            },
        }
        parsed = sync.parse_wrapped_summary_dict(summary)
        self.assertEqual(parsed["responses"], 6500)
        self.assertEqual(parsed["sessions"], 660)
        self.assertEqual(parsed["machinesCount"], 2)
        self.assertEqual(parsed["costUsd"], 170.5)
        self.assertNotIn("<", parsed["topModel"])
        self.assertNotIn(">", parsed["topModel"])
        self.assertIn("gemini-4-neon", parsed["topModel"])


class LimitRecorderTests(unittest.TestCase):
    def test_normalize_windows_and_percents(self) -> None:
        self.assertEqual(record_limits.normalize_window("agy", "Session (5-hour)", "Session"), "gemini-5h")
        self.assertEqual(record_limits.normalize_window("agy", "Weekly (7-day)", "Weekly"), "gemini-weekly")
        self.assertEqual(record_limits.normalize_window("agy", "Claude/GPT Weekly", ""), "3p-weekly")
        self.assertEqual(record_limits.normalize_window("claude", "Session (5-hour)", ""), "five_hour")
        self.assertEqual(record_limits.normalize_window("opencode", "Monthly", ""), "monthly")
        self.assertEqual(record_limits.normalize_percent(0.3408), 34.1)

    def test_collect_from_usage_dir_with_malicious_label(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "claude.json").write_text(
                json.dumps(
                    {
                        "tierLabel": "<script>pro</script>",
                        "updatedAt": "2026-12-14T15:00:00.123Z",
                        "limits": [
                            {
                                "label": "Session (5-hour)",
                                "percent": 0.25,
                                "resetsAt": "2026-12-14T20:00:00Z",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            rows, providers = record_limits.collect_from_usage_dir(d)
            self.assertEqual(providers, ["claude"])
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["window"], "five_hour")
            self.assertEqual(rows[0]["used_percent"], 25.0)
            self.assertEqual(rows[0]["plan"], "pro")


class ReviewTests(unittest.TestCase):
    def test_review_prompt_mentions_code_and_full_md(self) -> None:
        prompt = trigger_full_review.build_prompt("WBA-TEST-123")
        self.assertIn("WBA-TEST-123", prompt)
        self.assertIn("FULL.md", prompt)
        self.assertIn("full_logs.py", prompt)


if __name__ == "__main__":
    unittest.main()
