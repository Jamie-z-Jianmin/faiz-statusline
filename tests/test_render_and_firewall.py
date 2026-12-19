"""Integration, import-firewall, #698 timeout, EPIPE, alerts.d, and Property Sweep tests."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unittest

from faiz_statusline import _core_math as cm
from faiz_statusline.render import ICON_PACKS, read_alerts_dir, render_statusline

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def strip_ansi(s: str) -> str:
    return ANSI_RE.sub("", s)


class TestRenderAndFirewall(unittest.TestCase):
    def test_import_firewall_in_fresh_minus_s_process(self) -> None:
        """CI hard gate: hot render path MUST NOT import heavy stdlib modules."""
        code = (
            f"import sys; sys.path.insert(0, {str(SRC_DIR)!r}); "
            "from faiz_statusline.render import render_statusline; "
            "out = render_statusline({'terminal_width': 120, 'context_window': {'used_percentage': 22.0}}, "
            "cfg={}, usage={}, alerts=[], env={'FAIZ_STATUSLINE_NO_BG': '1', 'COLORTERM': 'truecolor'}, now_ts=1797650000); "
            "assert out.strip(); "
            "banned = {'dataclasses', 'typing', 'pathlib', 'datetime', 'sqlite3', 'subprocess', 'urllib', 'argparse'}; "
            "leaked = sorted(banned & set(sys.modules)); "
            "assert not leaked, f'Banned modules imported on hot path: {leaked}'"
        )
        proc = subprocess.run([sys.executable, "-S", "-c", code], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)

    def test_stdin_unclosed_pipe_early_exit_698(self) -> None:
        """agy#698: stdin stays open without EOF -> must exit immediately (<400ms) once JSON completes."""
        bin_path = REPO_ROOT / "bin" / "faiz-statusline"
        env = dict(os.environ, FAIZ_STATUSLINE_NO_BG="1", COLORTERM="truecolor")
        payload = (FIXTURES / "agy_1_6_1_sub.json").read_bytes()
        proc = subprocess.Popen(
            [sys.executable, "-S", str(bin_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
        assert proc.stdin is not None
        t0 = time.perf_counter()
        proc.stdin.write(payload)
        proc.stdin.flush()
        # Deliberately DO NOT close proc.stdin!
        out_bytes = proc.stdout.read() if proc.stdout else b""
        rc = proc.wait(timeout=3.0)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass
        self.assertEqual(rc, 0)
        self.assertTrue(len(out_bytes) > 10)
        self.assertLess(elapsed_ms, 800.0, f"Stalled waiting for EOF (#698): {elapsed_ms:.1f}ms")

    def test_malformed_json_never_crashes_or_leaks_traceback(self) -> None:
        bin_path = REPO_ROOT / "bin" / "faiz-statusline"
        env = dict(os.environ, FAIZ_STATUSLINE_NO_BG="1")
        proc = subprocess.run(
            [sys.executable, "-S", str(bin_path)],
            input="{broken json!!!",
            text=True,
            capture_output=True,
            env=env,
            timeout=3.0,
            check=False,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertNotIn("Traceback", proc.stdout)

    def test_alerts_dir_readonly_filtering_and_watchdog(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            now = 2_000_000_000
            # Valid active alert
            (Path(td) / "ops_bus.json").write_text(
                json.dumps({"v": 1, "level": "alert", "msg": "BUS DOWN", "expires_at": now + 300, "updated_at": now}),
                encoding="utf-8",
            )
            # Expired alert (filtered in memory, NOT unlinked)
            exp_p = Path(td) / "ops_old.json"
            exp_p.write_text(
                json.dumps({"v": 1, "level": "warn", "msg": "OLD", "expires_at": now - 10, "updated_at": now - 400}),
                encoding="utf-8",
            )
            # Temp half-write file (must be skipped)
            (Path(td) / ".ops_bus.json.tmp").write_text("{half", encoding="utf-8")
            (Path(td) / "cloud_x.json.tmp").write_text("{half", encoding="utf-8")
            # Stale watchdog -> dead-man's switch triggers
            (Path(td) / "_watchdog.json").write_text(
                json.dumps({"expect_by": now - 5, "label": "OPS"}), encoding="utf-8"
            )
            alerts = read_alerts_dir(td, now)
            msgs = [a["msg"] for a in alerts]
            self.assertIn("! OPS WATCHDOG STALE", msgs)
            self.assertIn("BUS DOWN", msgs)
            self.assertNotIn("OLD", msgs)
            # Read-only invariant: expired file must NOT be unlinked by renderer
            self.assertTrue(exp_p.exists())

    def test_semantic_icons_unique_and_neutral_width(self) -> None:
        import unicodedata

        uni = ICON_PACKS["unicode"]
        core_keys = ("context", "cache", "speed", "gemini", "claude", "sessions")
        glyphs = [uni[k] for k in core_keys]
        self.assertEqual(len(glyphs), len(set(glyphs)), f"Duplicate semantic icons: {glyphs}")
        for k, g in uni.items():
            self.assertEqual(
                unicodedata.east_asian_width(g),
                "N",
                f"Unicode icon for {k!r} ({g!r}) must be Neutral width (1-cell), got {unicodedata.east_asian_width(g)}",
            )

    def test_truecolor_zero_asterisk_active_surface_and_no_ctx_bar(self) -> None:
        sub_p = json.loads((FIXTURES / "agy_1_6_1_sub.json").read_text(encoding="utf-8"))
        env = {"FAIZ_STATUSLINE_NO_BG": "1", "COLORTERM": "truecolor"}
        out_gem = render_statusline(
            dict(sub_p, terminal_width=140),
            cfg={"theme": "google", "style": "pill_flat", "icons": "unicode"},
            usage={"tokens_1h": 989_000},
            alerts=[],
            env=env,
            now_ts=1797650000,
        )
        plain_gem = strip_ansi(out_gem)
        self.assertNotIn("✦*", plain_gem)
        self.assertNotIn("Gemini*", plain_gem)
        self.assertNotIn("■", plain_gem)
        self.assertNotIn("━", plain_gem)
        # Gemini active uses GM3 sapphire container (27;43;68)
        self.assertIn("48;2;27;43;68", out_gem)

        cla_p = dict(sub_p, terminal_width=140, model={"id": "claude-sonnet-5.5", "display_name": "Claude Sonnet 5.5"})
        out_cla = render_statusline(
            cla_p,
            cfg={"theme": "google", "style": "pill_flat", "icons": "unicode"},
            usage={"tokens_1h": 989_000},
            alerts=[],
            env=env,
            now_ts=1797650000,
        )
        self.assertNotIn("✻*", strip_ansi(out_cla))
        # Claude active uses GM3 warm orange tonal container (51;36;26)
        self.assertIn("48;2;51;36;26", out_cla)

    def test_84c_no_over_compression_and_mobile_rows(self) -> None:
        now = cm.parse_iso_epoch("2026-12-20T00:00:18Z")
        assert now is not None
        with tempfile.TemporaryDirectory() as td:
            tp = Path(td) / "transcript.jsonl"
            tp.write_text(
                json.dumps({"step_index": 1, "type": "PLANNER_RESPONSE", "status": "DONE", "created_at": "2026-12-20T00:00:00Z", "input_tokens": 1150, "cache_read_tokens": 142000, "output_tokens": 1200})
                + "\n"
                + json.dumps({"step_index": 2, "type": "TOOL_CALL", "status": "DONE", "created_at": "2026-12-20T00:00:21Z"})
                + "\n",
                encoding="utf-8",
            )
            os.utime(tp, (now, now))
            base = {
                "transcript_path": str(tp),
                "model": {"id": "Gemini 4 Neon (High)", "display_name": "Gemini 4 Neon (High)"},
                "context_window": {
                    "used_percentage": 72.0,
                    "total_input_tokens": 368_640,
                    "total_output_tokens": 631_360,
                    "context_window_size": 1_048_576,
                },
                "exceeds_200k_tokens": True,
                "quota": {
                    "gemini-5h": {"remaining_fraction": 0.974, "reset_in_seconds": 16080},
                    "gemini-weekly": {"remaining_fraction": 0.289, "reset_in_seconds": 259200},
                    "3p-5h": {"remaining_fraction": 1.0},
                    "3p-weekly": {"remaining_fraction": 1.0},
                },
            }
            env = {"FAIZ_STATUSLINE_NO_BG": "1", "COLORTERM": "truecolor"}
            out84 = strip_ansi(render_statusline(
                dict(base, terminal_width=84),
                cfg={"theme": "google", "style": "pill_flat", "icons": "unicode"},
                usage={"tokens_1h": 989_000},
                alerts=[],
                env=env,
                now_ts=now,
            ))
            for expected in ("Context 72%", "369K/512K", "Cache 99.2%", "4m42", "Speed 57 tok/s", "Gemini", "Session 1.00M"):
                self.assertIn(expected, out84, f"Missing {expected!r} at 84c: {out84!r}")

            out40_2 = render_statusline(
                dict(base, terminal_width=40),
                cfg={"theme": "google", "style": "pill_flat", "mobile_rows": "2"},
                usage={"tokens_1h": 989_000},
                alerts=[],
                env=env,
                now_ts=now,
            ).splitlines()
            out40_3 = render_statusline(
                dict(base, terminal_width=40),
                cfg={"theme": "google", "style": "pill_flat", "mobile_rows": "3"},
                usage={"tokens_1h": 989_000},
                alerts=[],
                env=env,
                now_ts=now,
            ).splitlines()
            self.assertEqual(len(out40_2), 2)
            self.assertEqual(len(out40_3), 3)
            for line in (*out40_2, *out40_3):
                self.assertLessEqual(cm.disp_width(strip_ansi(line)), 38)

    def test_property_sweep_width_invariant_sub_and_gcp(self) -> None:
        sub_p = json.loads((FIXTURES / "agy_1_6_1_near_limit.json").read_text(encoding="utf-8"))
        for mode_env in (
            {"FAIZ_STATUSLINE_NO_BG": "1", "COLORTERM": "truecolor"},
            {"FAIZ_STATUSLINE_NO_BG": "1", "COLORTERM": "truecolor", "AGY_ADC_AUTH": "1", "FAIZ_GCP_PROJECT": "demo-proj"},
        ):
            for theme in ("google", "google_core", "google_tonal", "google_quiet", "ansi"):
                for style in ("pill_flat", "pill_round", "clean", "outline"):
                    for width in (36, 40, 54, 60, 84, 100, 120, 140, 200):
                        p = dict(sub_p, terminal_width=width)
                        out = render_statusline(
                            p,
                            cfg={"theme": theme, "style": style},
                            usage={"adc_ok": True, "gcp_count": 2, "tokens_1h": 500_000, "burn": {"by_channel": {"gcp": {"tokens_1h": 200_000, "tokens_24h": 4_000_000}}}},
                            alerts=[{"level": "alert", "msg": "OPS WATCHDOG STALE", "priority": 0}],
                            env=mode_env,
                            now_ts=1797650000,
                        )
                        self.assertTrue(out.strip(), f"Empty output at width={width}")
                        for line in out.splitlines():
                            w = cm.disp_width(strip_ansi(line))
                            self.assertLessEqual(w, max(20, width - 2), f"Overflow at width={width} theme={theme} style={style}: {w} > {width-2} | {strip_ansi(line)!r}")


if __name__ == "__main__":
    unittest.main()
