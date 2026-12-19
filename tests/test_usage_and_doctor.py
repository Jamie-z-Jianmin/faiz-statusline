"""Tests for usage_probe, store backward compatibility, doctor sandbox safety, config DX, and cleanroom privacy."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import re
import tempfile
import unicodedata
import unittest
from unittest.mock import patch

from faiz_statusline import _core_math as cm
from faiz_statusline.__main__ import build_parser, main
from faiz_statusline.config import (
    CAPSULE_COLOR_KEYS,
    DEFAULT_CONFIG,
    format_config_card,
    load_config,
    normalize_config,
    save_config,
)
from faiz_statusline.doctor import run_doctor_checks
from faiz_statusline.store import write_usage_snapshot
from faiz_statusline.usage_probe import parse_usage_json

REPO_ROOT = Path(__file__).resolve().parent.parent
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
FORBIDDEN_GLYPHS = ("·", "│", "─", "█", "…", "■", "□", "━")


def _strip_ansi(s: str) -> str:
    return ANSI_RE.sub("", s)


def _is_cjk(ch: str) -> bool:
    cp = ord(ch)
    return (
        0x4E00 <= cp <= 0x9FFF
        or 0x3400 <= cp <= 0x4DBF
        or 0xF900 <= cp <= 0xFAFF
        or 0x3000 <= cp <= 0x303F
    )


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
            self.assertEqual(saved["version"], 3)
            self.assertNotIn("indicator", saved)
            self.assertNotIn("auto_wrap", saved)
            loaded = load_config(path=p)
            self.assertEqual(loaded["compaction_limit"], 256000)

    def _run_cli(self, argv: list[str], *, env_extra: dict[str, str]) -> tuple[int, str, str]:
        out_buf = io.StringIO()
        err_buf = io.StringIO()
        clean_env = {k: v for k, v in os.environ.items() if k not in ("FORCE_COLOR", "NO_COLOR", "COLUMNS", "FAIZ_STATUSLINE_CONFIG")}
        clean_env.update(env_extra)
        with patch.dict(os.environ, clean_env, clear=True):
            with redirect_stdout(out_buf), redirect_stderr(err_buf):
                rc = main(argv)
        return rc, out_buf.getvalue(), err_buf.getvalue()

    def _assert_card_invariants(self, card: str, width: int, ctx: str) -> None:
        plain = _strip_ansi(card)
        for bad in FORBIDDEN_GLYPHS:
            self.assertNotIn(bad, plain, f"Forbidden glyph {bad!r} in {ctx}")
        lines = plain.splitlines()
        self.assertTrue(len(lines) >= 8, f"Expected full 3-tier card in {ctx}, got {len(lines)} lines")
        for line in lines:
            w = cm.disp_width(line)
            self.assertLessEqual(w, width, f"Card overflow ({ctx}): {w} > {width} | {line!r}")
            for ch in line:
                if _is_cjk(ch):
                    continue
                eaw = unicodedata.east_asian_width(ch)
                self.assertIn(eaw, ("N", "Na"), f"Non-CJK glyph {ch!r} (U+{ord(ch):04X}) has eaw={eaw!r} in {ctx}")

    def test_config_json_and_show_card_en_zh(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg_p = Path(td) / "cfg.json"
            # --json returns valid JSON without dead keys
            rc, out, err = self._run_cli(["config", "--json"], env_extra={"FAIZ_STATUSLINE_CONFIG": str(cfg_p)})
            self.assertEqual(rc, 0)
            self.assertEqual(err, "")
            parsed = json.loads(out)
            self.assertEqual(parsed["version"], 3)
            self.assertNotIn("indicator", parsed)
            self.assertNotIn("auto_wrap", parsed)
            self.assertFalse(cfg_p.exists(), "Read-only config --json must not write config file")

            # --show renders readable 3-tier card in en & zh with strict width & eaw invariants
            for lang, expected_tokens in (
                ("en", ("Preset & Appearance", "Modules & Color Overrides", "Layout & Thresholds", "preset=pills", "all auto")),
                ("zh", ("预设与外观", "模块与配色覆盖", "布局与阈值", "preset=pills", "全部自动")),
            ):
                save_config({"language": lang}, path=cfg_p)
                for width in (48, 60, 88):
                    rc, out, err = self._run_cli(
                        ["config", "--show"],
                        env_extra={"FAIZ_STATUSLINE_CONFIG": str(cfg_p), "COLUMNS": str(width)},
                    )
                    self.assertEqual(rc, 0)
                    self.assertEqual(err, "")
                    self._assert_card_invariants(out, width, f"config --show lang={lang} w={width}")
                    plain = _strip_ansi(out)
                    for tok in expected_tokens:
                        self.assertIn(tok, plain, f"Missing {tok!r} in {lang} card")

            # Direct helper check with color=True + overrides + disabled module + ascii icons
            custom_cfg = normalize_config({
                "theme": "nord",
                "style": "stream",
                "line_gap": "none",
                "icons": "ascii",
                "modules": {"speed": False},
                "capsule_colors": {"gemini": "green", "claude": "yellow", "cache": "blue"},
            })
            colored = format_config_card(custom_cfg, width=52, color=True, env={"COLORTERM": "truecolor"})
            self.assertIn("\x1b[", colored)
            self._assert_card_invariants(colored, 52, "format_config_card color=True w=52")
            self.assertIn("gemini=green", _strip_ansi(colored))
            self.assertIn("- speed", _strip_ansi(colored))

    def test_config_capsule_color_appends_dual_width_preview_with_force_color(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg_p = Path(td) / "cfg.json"
            rc, out, err = self._run_cli(
                ["config", "--capsule-color", "gemini=green"],
                env_extra={
                    "FAIZ_STATUSLINE_CONFIG": str(cfg_p),
                    "FORCE_COLOR": "1",
                    "COLORTERM": "truecolor",
                    "COLUMNS": "88",
                },
            )
            self.assertEqual(rc, 0)
            self.assertEqual(err, "")
            self.assertIn("\x1b[", out)
            plain = _strip_ansi(out)
            self.assertIn("Preset & Appearance", plain)
            self.assertIn("gemini=green", plain)
            self.assertIn("138c", plain)
            self.assertIn("76c", plain)
            # Confirm persisted value on disk
            saved = json.loads(cfg_p.read_text(encoding="utf-8"))
            self.assertEqual(saved["capsule_colors"]["gemini"], "green")

    def test_config_clear_colors_preserves_other_fields(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg_p = Path(td) / "cfg.json"
            save_config(
                {
                    "theme": "tokyo_night",
                    "modules": {"speed": False, "cache": False},
                    "capsule_colors": {"gemini": "green", "claude": "red"},
                },
                path=cfg_p,
            )
            rc, out, err = self._run_cli(
                ["config", "--clear-colors"],
                env_extra={"FAIZ_STATUSLINE_CONFIG": str(cfg_p)},
            )
            self.assertEqual(rc, 0)
            self.assertEqual(err, "")
            parsed = json.loads(out)
            self.assertEqual(parsed["theme"], "tokyo_night")
            self.assertFalse(parsed["modules"]["speed"])
            self.assertFalse(parsed["modules"]["cache"])
            self.assertTrue(parsed["modules"]["context"])
            self.assertEqual(parsed["capsule_colors"], {k: "auto" for k in CAPSULE_COLOR_KEYS})

    def test_config_legacy_dead_keys_stripped_with_stderr_deprecation(self) -> None:
        self.assertNotIn("indicator", DEFAULT_CONFIG)
        self.assertNotIn("auto_wrap", DEFAULT_CONFIG)
        norm = normalize_config({"version": 2, "indicator": "ring", "auto_wrap": False, "theme": "catppuccin"})
        self.assertEqual(norm["version"], 3)
        self.assertEqual(norm["theme"], "catppuccin")
        self.assertNotIn("indicator", norm)
        self.assertNotIn("auto_wrap", norm)

        # Verify hidden from --help
        help_buf = io.StringIO()
        parser = build_parser()
        for act in parser._subparsers._group_actions:
            cfg_parser = act.choices["config"]
            cfg_parser.print_help(file=help_buf)
        help_txt = help_buf.getvalue()
        self.assertNotIn("--indicator", help_txt)
        self.assertNotIn("--auto-wrap", help_txt)

        with tempfile.TemporaryDirectory() as td:
            cfg_p = Path(td) / "cfg.json"
            # Seed legacy file containing both dead keys
            cfg_p.write_text(
                json.dumps({"version": 3, "theme": "nord", "indicator": "ring", "auto_wrap": False}),
                encoding="utf-8",
            )
            rc, out, err = self._run_cli(
                ["config", "--indicator", "bar", "--auto-wrap", "off"],
                env_extra={"FAIZ_STATUSLINE_CONFIG": str(cfg_p)},
            )
            self.assertEqual(rc, 0)
            err_lines = [ln for ln in err.splitlines() if ln.strip()]
            self.assertEqual(len(err_lines), 1, f"Expected 1-line deprecation warning, got: {err!r}")
            self.assertIn("--indicator", err_lines[0])
            self.assertIn("--auto-wrap", err_lines[0])
            self.assertIn("deprecated", err_lines[0].lower())
            parsed = json.loads(out)
            self.assertEqual(parsed["theme"], "nord")
            self.assertNotIn("indicator", parsed)
            self.assertNotIn("auto_wrap", parsed)
            on_disk = json.loads(cfg_p.read_text(encoding="utf-8"))
            self.assertNotIn("indicator", on_disk)
            self.assertNotIn("auto_wrap", on_disk)
            self.assertEqual(on_disk["version"], 3)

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
