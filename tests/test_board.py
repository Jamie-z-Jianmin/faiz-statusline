"""Comprehensive unit and CLI tests for `faiz-statusline board` (`status` / `inspect`)."""

from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from unittest.mock import patch

from faiz_statusline import _core_math as cm
from faiz_statusline.__main__ import build_parser, main
from faiz_statusline.board import (
    build_board_data,
    clamp_width,
    read_board_alerts,
    render_board,
    resolve_use_color,
    run_board,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
FORBIDDEN_GLYPHS = ("·", "│", "─", "█", "…", "■", "□", "━")


def strip_ansi(s: str) -> str:
    return ANSI_RE.sub("", s)


def _is_cjk_char(ch: str) -> bool:
    cp = ord(ch)
    return (
        0x4E00 <= cp <= 0x9FFF
        or 0x3400 <= cp <= 0x4DBF
        or 0xF900 <= cp <= 0xFAFF
        or 0x3000 <= cp <= 0x303F
    )


def _sample_sub_usage(now_ts: int, *, age: int = 45, dual_channel: bool = False) -> dict:
    fetched = now_ts - age
    # Gemini 5h: 18% remaining with 2h30m left (elapsed 2h30m = 50%, used 82% -> 1.64x over-pace -> ETA ~32m!)
    # Gemini W: 25.57% remaining with 11h14m left
    # Claude 5h: 64.25% remaining with 3h10m left
    # Claude W: 100.0% full
    by_ch_gcp = {"tokens_1h": 220_000, "tokens_24h": 3_400_000, "cache_hit_rate": 0.91, "active_sessions": 2} if dual_channel else {
        "tokens_1h": 0,
        "tokens_24h": 0,
        "cache_hit_rate": 0.0,
        "active_sessions": 0,
    }
    return {
        "fetched_at": "2026-12-19T18:30:00+00:00",
        "fetched_epoch": fetched,
        "pty_fetched_epoch": fetched,
        "source": "cli_json",
        "stale": False,
        "account": "user@example.com",
        "buckets": [
            {
                "group_name": "GEMINI MODELS",
                "models": ["Gemini Neon", "Gemini Carbon"],
                "five_hour_pct": 18.0,
                "five_hour_refresh": "Refreshes in 2h 30m",
                "weekly_pct": 25.57,
                "weekly_refresh": "Refreshes in 11h 14m",
            },
            {
                "group_name": "CLAUDE AND GPT MODELS",
                "models": ["Claude Opus 5.5", "Claude Sonnet 5.5"],
                "five_hour_pct": 64.25,
                "five_hour_refresh": "Refreshes in 3h 10m",
                "weekly_pct": 100.0,
                "weekly_refresh": "Quota available",
            },
        ],
        "sub_5h_pct": 18.0,
        "sub_wk_pct": 25.57,
        "claude_5h_pct": 64.25,
        "claude_wk_pct": 100.0,
        "sub_5h_reset_at_epoch": now_ts + 9000,
        "sub_wk_reset_at_epoch": now_ts + 40440,
        "channels": {"sub_count": 4, "gcp_count": 2 if dual_channel else 0, "quota_project": "", "active_auth_method": "consumer"},
        "sub_count": 4,
        "gcp_count": 2 if dual_channel else 0,
        "quota_gate": "WARN_SUB",
        "gcp_gate": "GREEN",
        "burn": {
            "tokens_1h": 980_000,
            "tokens_24h": 14_500_000,
            "cache_hit_rate": 0.9698,
            "active_sessions": 5,
            "by_model_24h": {
                "gemini-4-neon-high": 7_200_000,
                "gemini-4-neon-medium": 3_100_000,
                "claude-sonnet-5.5": 1_900_000,
                "gemini-4-carbon-high": 1_100_000,
                "claude-opus-5.5": 650_000,
                "gemini-helium-low": 350_000,
                "gemini-hydrogen-low": 200_000,
            },
            "by_channel": {
                "sub": {"tokens_1h": 760_000, "tokens_24h": 11_100_000, "cache_hit_rate": 0.972, "active_sessions": 3},
                "gcp": by_ch_gcp,
            },
            "gcp_tpm_60": 0,
            "gcp_rpm_60": 0,
            "gcp_active_cids": 0,
        },
    }


def _sample_gcp_usage(now_ts: int, *, adc_ok: bool = True) -> dict:
    fetched = now_ts - 20
    return {
        "fetched_at": "2026-12-19T18:35:00+00:00",
        "fetched_epoch": fetched,
        "source": "local",
        "stale": False,
        "buckets": [],
        "channels": {"sub_count": 0, "gcp_count": 3, "quota_project": "demo-gcp-prod", "active_auth_method": "adc"},
        "sub_count": 0,
        "gcp_count": 3,
        "adc_ok": adc_ok,
        "adc_project_id": "demo-gcp-prod",
        "adc_error": None if adc_ok else "OAuth refresh failed",
        "gcp_tpm_60": 1_250_000,
        "gcp_rpm_60": 14,
        "gcp_active_cids": 2,
        "gcp_gate": "WARN_RATE" if adc_ok else "ALERT_ADC",
        "burn": {
            "tokens_1h": 1_400_000,
            "tokens_24h": 18_200_000,
            "cache_hit_rate": 0.942,
            "active_sessions": 2,
            "by_model_24h": {"gemini-4-neon-high": 15_000_000, "gemini-4-carbon-high": 3_200_000},
            "by_channel": {
                "sub": {"tokens_1h": 0, "tokens_24h": 0, "cache_hit_rate": 0.0, "active_sessions": 0},
                "gcp": {"tokens_1h": 1_400_000, "tokens_24h": 18_200_000, "cache_hit_rate": 0.942, "active_sessions": 2},
            },
            "gcp_tpm_60": 1_250_000,
            "gcp_rpm_60": 14,
            "gcp_active_cids": 2,
        },
    }


class TestBoard(unittest.TestCase):
    def _assert_cjk_width_safe(self, text: str, context: str) -> None:
        plain = strip_ansi(text)
        for bad in FORBIDDEN_GLYPHS:
            self.assertNotIn(bad, plain, f"Forbidden glyph {bad!r} leaked in {context}: {plain!r}")
        for ch in plain:
            if ord(ch) < 128 or _is_cjk_char(ch):
                continue
            eaw = unicodedata.east_asian_width(ch)
            self.assertIn(
                eaw,
                ("N", "Na"),
                f"Non-ASCII non-CJK glyph {ch!r} (U+{ord(ch):04X}) has unsafe eaw={eaw!r} in {context}",
            )

    def test_sub_mode_widths_en_zh_and_glyph_invariants(self) -> None:
        now = 1_797_705_300
        usage = _sample_sub_usage(now, age=65, dual_channel=True)
        env = {"COLORTERM": "truecolor"}

        for lang in ("en", "zh"):
            for icons in ("unicode", "nerd", "ascii"):
                cfg = {"language": lang, "theme": "google", "style": "stream", "line_gap": "none", "icons": icons}
                data = build_board_data(usage=usage, cfg=cfg, alerts=[], env=env, now_ts=now)
                for width in (48, 68, 88, 120):
                    for use_color in (True, False):
                        out = render_board(data, width=width, use_color=use_color, env=env)
                        lines = out.splitlines()
                        self.assertLessEqual(
                            len(lines),
                            22,
                            f"Line budget exceeded ({len(lines)} > 22) for lang={lang} w={width}",
                        )
                        plain = strip_ansi(out)
                        if not use_color:
                            self.assertNotIn("\x1b[", out)
                        # Strictly 0 alert lines when alerts empty
                        self.assertNotIn("Active Alerts", plain)
                        self.assertNotIn("活动告警", plain)
                        self._assert_cjk_width_safe(out, f"sub lang={lang} icons={icons} w={width}")
                        for line in lines:
                            dw = cm.disp_width(strip_ansi(line))
                            self.assertLessEqual(
                                dw,
                                width,
                                f"Line overflow ({dw} > {width}) lang={lang} icons={icons}: {strip_ansi(line)!r}",
                            )

        # Verify specific Sub content at width=88
        data_en = build_board_data(usage=usage, cfg={"language": "en", "icons": "unicode"}, alerts=[], env=env, now_ts=now)
        plain_88 = strip_ansi(render_board(data_en, width=88, use_color=False, env=env))
        self.assertIn("Faiz StatusLine Board", plain_88)
        self.assertIn("Subscription", plain_88)
        self.assertIn("Gemini 5h", plain_88)
        self.assertIn("Gemini  W", plain_88)
        self.assertIn("Claude 5h", plain_88)
        self.assertIn("Claude  W", plain_88)
        self.assertIn("▰", plain_88)
        self.assertIn("▱", plain_88)
        self.assertIn("18.00%", plain_88)
        self.assertIn("25.57%", plain_88)
        self.assertIn("↻2h30m", plain_88)
        self.assertIn("↻11h14m", plain_88)
        self.assertIn("↻full", plain_88)
        self.assertIn("1.64x", plain_88)
        self.assertIn("ETA ~32m!", plain_88)
        # Top 5 models + others (2)
        self.assertIn("gemini-4-neon-high", plain_88)
        self.assertIn("claude-opus-5.5", plain_88)
        self.assertIn("others (2)", plain_88)
        self.assertNotIn("gemini-helium-low", plain_88)
        # Channel split shown when both sub & gcp > 0
        self.assertIn("Channels:", plain_88)

        # Channel split hidden when only sub > 0
        usage_sub_only = _sample_sub_usage(now, age=65, dual_channel=False)
        data_sub_only = build_board_data(usage=usage_sub_only, cfg={"language": "en"}, alerts=[], env=env, now_ts=now)
        plain_sub_only = strip_ansi(render_board(data_sub_only, width=88, use_color=False, env=env))
        self.assertNotIn("Channels:", plain_sub_only)
        self.assertFalse(data_sub_only["burn"]["show_channel_split"])

    def test_stale_snapshot_badge(self) -> None:
        now = 1_797_705_300
        usage = _sample_sub_usage(now, age=420)
        data_en = build_board_data(usage=usage, cfg={"language": "en"}, alerts=[], env={}, now_ts=now)
        data_zh = build_board_data(usage=usage, cfg={"language": "zh"}, alerts=[], env={}, now_ts=now)
        self.assertTrue(data_en["freshness"]["stale"])
        self.assertIn("[STALE]", render_board(data_en, width=88, use_color=False))
        self.assertIn("[已过期]", render_board(data_zh, width=88, use_color=False))

    def test_gcp_adc_mode_explicit_and_inferred(self) -> None:
        now = 1_797_705_300
        usage_ok = _sample_gcp_usage(now, adc_ok=True)
        usage_err = _sample_gcp_usage(now, adc_ok=False)

        # Inferred GCP mode (no AGY_ADC_AUTH, but Sub buckets absent & GCP data present)
        for lang in ("en", "zh"):
            data_inf = build_board_data(usage=usage_ok, cfg={"language": lang}, alerts=[], env={}, now_ts=now)
            self.assertEqual(data_inf["channel"]["mode"], "gcp")
            for width in (48, 68, 88, 120):
                out = render_board(data_inf, width=width, use_color=False)
                self._assert_cjk_width_safe(out, f"gcp lang={lang} w={width}")
                lines = out.splitlines()
                self.assertLessEqual(len(lines), 22)
                for ln in lines:
                    self.assertLessEqual(cm.disp_width(ln), width, f"GCP overflow w={width}: {ln!r}")

        plain_ok = render_board(
            build_board_data(usage=usage_ok, cfg={"language": "en"}, alerts=[], env={"AGY_ADC_AUTH": "1"}, now_ts=now),
            width=88,
            use_color=False,
        )
        self.assertIn("GCP ADC (ADC:OK)", plain_ok)
        self.assertIn("60s TPM", plain_ok)
        self.assertIn("60s RPM", plain_ok)
        self.assertIn("1.2M", plain_ok)
        self.assertIn("demo-gcp-prod", plain_ok)
        self.assertIn("GCP Burn:", plain_ok)

        plain_err = render_board(
            build_board_data(usage=usage_err, cfg={"language": "en"}, alerts=[], env={"AGY_ADC_AUTH": "1"}, now_ts=now),
            width=88,
            use_color=False,
        )
        self.assertIn("GCP ADC (ADC:ERR)", plain_err)
        self.assertIn("ALERT_ADC", plain_err)

    def test_empty_cache_fallback(self) -> None:
        now = 1_797_705_300
        for lang, expected_tag in (("en", "[NO SNAPSHOT]"), ("zh", "[无快照]")):
            data = build_board_data(usage={}, cfg={"language": lang}, alerts=[], env={}, now_ts=now)
            self.assertFalse(data["freshness"]["has_snapshot"])
            for width in (48, 88):
                out = render_board(data, width=width, use_color=False)
                self.assertIn(expected_tag, out)
                self._assert_cjk_width_safe(out, f"empty lang={lang} w={width}")
                for ln in out.splitlines():
                    self.assertLessEqual(cm.disp_width(ln), width)

    def test_active_alerts_untruncated_and_watchdog_readonly(self) -> None:
        now = 2_000_000_000
        long_msg = "A2A event bus socket unresponsive for 180s on primary relay worker node"
        with tempfile.TemporaryDirectory() as td:
            adir = Path(td)
            (adir / "ops_bus.json").write_text(
                json.dumps({
                    "v": 1,
                    "level": "alert",
                    "source": "ops_bus",
                    "msg": long_msg,
                    "expires_at": now + 290,
                    "updated_at": now,
                }),
                encoding="utf-8",
            )
            exp_file = adir / "expired.json"
            exp_file.write_text(
                json.dumps({"v": 1, "level": "warn", "source": "old", "msg": "SHOULD BE FILTERED", "expires_at": now - 5}),
                encoding="utf-8",
            )
            (adir / ".hidden.json").write_text("{bad", encoding="utf-8")
            (adir / "partial.json.tmp").write_text("{bad", encoding="utf-8")
            (adir / "_watchdog.json").write_text(
                json.dumps({"expect_by": now - 42, "label": "OPS"}),
                encoding="utf-8",
            )

            alerts = read_board_alerts(adir, now)
            # Read-only invariant: expired file untouched
            self.assertTrue(exp_file.exists())
            self.assertEqual(len(alerts), 2)
            self.assertEqual(alerts[0]["source"], "watchdog")
            self.assertEqual(alerts[0]["msg"], "! OPS WATCHDOG STALE")
            self.assertEqual(alerts[0]["late_seconds"], 42)
            # Full raw msg preserved (len > 32, not truncated!)
            self.assertEqual(alerts[1]["msg"], long_msg)
            self.assertGreater(len(alerts[1]["msg"]), 32)
            self.assertEqual(alerts[1]["ttl_seconds"], 290)
            self.assertEqual(alerts[1]["source"], "ops_bus")

            data = build_board_data(usage=_sample_sub_usage(now), cfg={"language": "en"}, alerts=alerts, env={}, now_ts=now)
            out120 = render_board(data, width=120, use_color=False)
            self.assertIn("Active Alerts (2)", out120)
            self.assertIn(long_msg, out120)
            self.assertIn("4m50s", out120)
            self.assertIn("OPS WATCHDOG STALE", out120)
            self.assertLessEqual(len(out120.splitlines()), 22)
            self._assert_cjk_width_safe(out120, "alerts w=120")

            # At width 48, still strictly <= 48 and uses ".." (not U+2026)
            out48 = render_board(data, width=48, use_color=False)
            self._assert_cjk_width_safe(out48, "alerts w=48")
            for ln in out48.splitlines():
                self.assertLessEqual(cm.disp_width(ln), 48, f"Alert overflow w=48: {ln!r}")

    def test_json_schema_and_color_auto_detection(self) -> None:
        now = 1_797_705_300
        usage = _sample_sub_usage(now)
        data = build_board_data(usage=usage, cfg={"language": "en"}, alerts=[], env={}, now_ts=now)

        self.assertEqual(data["schema_version"], 1)
        for req_key in ("generated_at", "channel", "freshness", "quotas", "burn", "gcp", "alerts", "config"):
            self.assertIn(req_key, data)
        g5 = data["quotas"]["gemini_5h"]
        self.assertIsInstance(g5["pace"], dict)
        self.assertAlmostEqual(g5["pace"]["burn_rate"], 1.64, places=2)
        self.assertIsInstance(g5["eta_seconds"], int)
        self.assertGreater(g5["eta_seconds"], 0)
        for bkey in ("tokens_1h", "tokens_24h", "cache_hit_rate", "by_model_24h", "by_channel"):
            self.assertIn(bkey, data["burn"])

        # Color resolution rules
        self.assertFalse(resolve_use_color({}, no_color_flag=True, is_tty=True))
        self.assertFalse(resolve_use_color({"NO_COLOR": "1"}, no_color_flag=False, is_tty=True))
        self.assertFalse(resolve_use_color({}, no_color_flag=False, is_tty=False))
        self.assertTrue(resolve_use_color({"FORCE_COLOR": "1"}, no_color_flag=False, is_tty=False))
        self.assertTrue(resolve_use_color({}, no_color_flag=False, is_tty=True))

        # Width clamping
        self.assertEqual(clamp_width(10), 48)
        self.assertEqual(clamp_width(88), 88)
        self.assertEqual(clamp_width(500), 140)

    def test_cli_subcommands_flags_no_watch_and_refresh_fallback(self) -> None:
        parser = build_parser()
        # Aliases all parse cleanly
        for alias in ("board", "status", "inspect"):
            ns = parser.parse_args([alias, "-r", "--json", "--width", "92", "--no-color"])
            self.assertEqual(ns.subcmd, alias)
            self.assertTrue(ns.refresh)
            self.assertTrue(ns.json)
            self.assertEqual(ns.width, 92)
            self.assertTrue(ns.no_color)

        # --watch MUST NOT exist
        with self.assertRaises(SystemExit):
            with patch("sys.stderr", new_callable=io.StringIO):
                parser.parse_args(["board", "--watch"])

        # --refresh failure degrades gracefully to cached snapshot + top-bar notice
        with tempfile.TemporaryDirectory() as td:
            cdir = Path(td)
            cfg_path = cdir / "statusline_config.json"
            cfg_path.write_text(json.dumps({"language": "en", "theme": "google", "style": "stream", "line_gap": "none"}), encoding="utf-8")
            (cdir / "usage_snapshot.json").write_text(json.dumps(_sample_sub_usage(1_797_705_300)), encoding="utf-8")

            env_patch = {
                "FAIZ_STATUSLINE_CACHE_DIR": str(cdir),
                "FAIZ_STATUSLINE_CONFIG": str(cfg_path),
                "FAIZ_STATUSLINE_NO_BG": "1",
            }
            with patch.dict(os.environ, env_patch, clear=False):
                with patch("faiz_statusline.usage_probe.collect_and_persist_usage", side_effect=RuntimeError("agy offline")):
                    buf = io.StringIO()
                    with patch("sys.stdout", buf):
                        rc = run_board(argparse.Namespace(refresh=True, json=False, width=88, no_color=True))
                    self.assertEqual(rc, 0)
                    out = buf.getvalue()
                    self.assertIn("[REFRESH FAILED: cached]", out)
                    self.assertIn("Gemini 5h", out)

                # --json CLI execution via main()
                buf_json = io.StringIO()
                with patch("sys.stdout", buf_json):
                    rc_j = main(["inspect", "--json"])
                self.assertEqual(rc_j, 0)
                parsed = json.loads(buf_json.getvalue())
                self.assertEqual(parsed["schema_version"], 1)
                self.assertIn("pace", parsed["quotas"]["gemini_5h"])

    def test_board_lazy_import_not_loaded_on_other_subcommands(self) -> None:
        code = (
            f"import sys; sys.path.insert(0, {str(SRC_DIR)!r}); "
            "from faiz_statusline.__main__ import build_parser; "
            "build_parser().parse_args(['doctor', '--json']); "
            "assert 'faiz_statusline.board' not in sys.modules, 'board.py must be lazy-imported only on board/status/inspect'"
        )
        proc = subprocess.run([sys.executable, "-S", "-c", code], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)


if __name__ == "__main__":
    unittest.main()
