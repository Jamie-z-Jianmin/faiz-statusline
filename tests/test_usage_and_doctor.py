"""Tests for usage_probe, store backward compatibility, doctor sandbox safety, and cleanroom privacy."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from faiz_statusline.config import load_config, save_config
from faiz_statusline.doctor import run_doctor_checks
from faiz_statusline.store import write_usage_snapshot
from faiz_statusline.usage_probe import parse_usage_json

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestUsageDoctorAndCleanroom(unittest.TestCase):
    def test_parse_usage_json_and_store_compat(self) -> None:
        raw = json.dumps({
            "status": "OK",
            "command": {
                "data": {
                    "groups": [
                        {
                            "name": "GEMINI MODELS",
                            "description": "Models within this group: Gemini 4 Neon, Gemini 4 Hydrogen",
                            "buckets": [
                                {"id": "gemini-5h", "window": "5h", "remaining_fraction": 0.818, "reset_time": "2026-12-19T16:00:00Z"},
                                {"id": "gemini-weekly", "window": "weekly", "remaining_fraction": 0.341, "reset_time": "2026-12-20T12:00:00Z"},
                            ],
                        },
                        {
                            "name": "CLAUDE AND GPT MODELS",
                            "description": "Models within this group: Claude Sonnet 5.5",
                            "buckets": [
                                {"id": "3p-5h", "window": "5h", "remaining_fraction": 1.0},
                                {"id": "3p-weekly", "window": "weekly", "remaining_fraction": 1.0},
                            ],
                        },
                    ]
                }
            },
        })
        parsed = parse_usage_json(raw, now_epoch=1797685200)
        self.assertEqual(len(parsed["buckets"]), 2)
        with tempfile.TemporaryDirectory() as td:
            out = write_usage_snapshot({
                "fetched_at": "2026-12-19T13:00:00+00:00",
                "fetched_epoch": 1797685200,
                "account": "user@example.com",
                "buckets": parsed["buckets"],
                "channels": {"sub_count": 2, "gcp_count": 0},
                "burn": {"tokens_1h": 1000, "tokens_24h": 5000, "cache_hit_rate": 0.9, "gcp_tpm_60": 0, "gcp_rpm_60": 0, "gcp_active_cids": 0},
                "source": "cli_json",
            }, cache_dir=Path(td))
            self.assertAlmostEqual(out["sub_5h_pct"], 81.8, places=1)
            self.assertAlmostEqual(out["sub_wk_pct"], 34.1, places=1)
            self.assertEqual(out["pty_fetched_epoch"], 1797685200)
            self.assertEqual(out["quota_gate"], "GREEN")

    def test_doctor_handles_sandbox_permission_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fake_entry = Path(td) / "faiz-statusline"
            fake_entry.write_text("#!/bin/sh\n", encoding="utf-8")
            fake_entry.chmod(0o755)
            fake_settings = Path(td) / "settings.json"
            with patch.object(Path, "exists", side_effect=PermissionError("sandbox blocked")):
                rep = run_doctor_checks(
                    home=Path(td),
                    settings_path=fake_settings,
                    entry_path=fake_entry,
                    managed_py_path=fake_entry,
                    cache_dir=Path(td),
                )
            by_id = {c["id"]: c for c in rep["checks"]}
            self.assertEqual(by_id["agy_settings"]["status"], "warn")
            self.assertIn("sandbox", by_id["agy_settings"]["detail"])

    def test_config_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "cfg.json"
            saved = save_config({"theme": "ansi", "style": "capsule", "compaction_limit": 256000}, path=p)
            self.assertEqual(saved["theme"], "ansi")
            loaded = load_config(path=p)
            self.assertEqual(loaded["compaction_limit"], 256000)

    def test_cleanroom_hygiene_and_zero_deps(self) -> None:
        """Public repo guard: zero hardcoded user paths, zero third-party UI/DB imports in src/."""
        forbidden_in_src = ("/Users/", "/home/", "import textual", "import rich", "import sqlite3")
        targets = list((REPO_ROOT / "src").rglob("*.py")) + [REPO_ROOT / "install.sh", REPO_ROOT / "README.md"]
        for f in targets:
            txt = f.read_text(encoding="utf-8", errors="ignore")
            for tok in forbidden_in_src:
                self.assertNotIn(tok, txt, f"Hygiene violation {tok!r} found in {f}")
        pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn("dependencies = []", pyproject)


if __name__ == "__main__":
    unittest.main()
