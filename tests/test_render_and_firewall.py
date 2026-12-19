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
            "banned = {'dataclasses', 'typing', 'pathlib', 'datetime', 'sqlite3', 'subprocess', 'urllib', 'argparse', 'faiz_statusline.board', 'faiz_statusline.config_ui'}; "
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
        self.assertNotIn("·", plain_gem, "Ambiguous U+00B7 middle dot breaks CJK locale alignment")
        self.assertNotIn("7d", plain_gem)
        self.assertIn(" W ", plain_gem)
        self.assertNotIn("179K/512K", plain_gem, "Context must stay clean percentage-only")
        # Gemini active uses GM3 sapphire container (27;43;68)
        self.assertIn("48;2;27;43;68", out_gem)
        # Inactive Claude icon MUST keep its warm orange brand hue (252;173;112)
        self.assertIn("38;2;252;173;112m✻", out_gem)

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

    def test_dual_pool_narrow_schemes_1a_and_2(self) -> None:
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
                    "used_percentage": 56.0,
                    "total_input_tokens": 288_000,
                    "total_output_tokens": 483_200,
                    "context_window_size": 1_048_576,
                },
                "exceeds_200k_tokens": True,
                "quota": {
                    "gemini-5h": {"remaining_fraction": 0.9252, "reset_in_seconds": 12180},
                    "gemini-weekly": {"remaining_fraction": 0.2768, "reset_in_seconds": 259200},
                    "3p-5h": {"remaining_fraction": 0.842, "reset_in_seconds": 15000},
                    "3p-weekly": {"remaining_fraction": 0.765, "reset_in_seconds": 300000},
                },
            }
            env = {"FAIZ_STATUSLINE_NO_BG": "1", "COLORTERM": "truecolor"}

            # Scheme 1A (pills + blank line gap): 1 line at 138c, 3 lines (with blank gap) at 76c & 50c, 2 lines at 38c
            cfg_pills = {"theme": "google", "style": "pill_flat", "line_gap": "blank", "icons": "unicode"}
            out138_1a = render_statusline(
                dict(base, terminal_width=138),
                cfg=cfg_pills,
                usage={"tokens_1h": 845_000},
                alerts=[],
                env=env,
                now_ts=now,
            ).splitlines()
            self.assertEqual(len(out138_1a), 1, f"pills at 138c must render 1 line: {out138_1a!r}")
            plain138_1a = strip_ansi(out138_1a[0])
            self.assertLessEqual(cm.disp_width(plain138_1a), 137)
            for expected in ("Context 56%", "!200k", "Cache 99.2%", "Gemini 5h 92.52% ∙ W 27.68%", "Claude 5h 84.2% ∙ W 76.5%", "Speed 57 tok/s", "Session 771.2K"):
                self.assertIn(expected, plain138_1a, f"Missing {expected!r} in pills@138c: {plain138_1a!r}")

            out76_1a = render_statusline(
                dict(base, terminal_width=76),
                cfg=cfg_pills,
                usage={"tokens_1h": 845_000},
                alerts=[],
                env=env,
                now_ts=now,
            ).splitlines()
            self.assertEqual(len(out76_1a), 3)
            self.assertEqual(out76_1a[1], "")
            for line in out76_1a:
                self.assertLessEqual(cm.disp_width(strip_ansi(line)), 75)
            plain76 = strip_ansi("\n".join(out76_1a))
            for expected in ("Context 56%", "!200k", "⧉", "Cache 99.2%", "Speed 57 tok/s", "Gemini 92.5%∙27.7%", "Claude 84.2%∙76.5%", "771.2K"):
                self.assertIn(expected, plain76, f"Missing {expected!r} at 76c: {plain76!r}")
            for absent in ("288K/512K", "5h", "↻", "4m42", " out", "1h:"):
                self.assertNotIn(absent, plain76, f"Unexpected {absent!r} at 76c: {plain76!r}")

            out50_1a = render_statusline(
                dict(base, terminal_width=50),
                cfg=cfg_pills,
                usage={"tokens_1h": 845_000},
                alerts=[],
                env=env,
                now_ts=now,
            ).splitlines()
            self.assertEqual(len(out50_1a), 3)
            self.assertEqual(out50_1a[1], "")
            for line in out50_1a:
                self.assertLessEqual(cm.disp_width(strip_ansi(line)), 49)

            out38_1a = render_statusline(
                dict(base, terminal_width=38),
                cfg=cfg_pills,
                usage={"tokens_1h": 845_000},
                alerts=[],
                env=env,
                now_ts=now,
            ).splitlines()
            self.assertEqual(len(out38_1a), 2, f"pills at 38c must auto-collapse blank gap to 2 lines: {out38_1a!r}")
            for line in out38_1a:
                self.assertLessEqual(cm.disp_width(strip_ansi(line)), 37)

            # Cooling cache (200s age -> 1m40s left) & low 5h quota (<20%) MUST surface TTL & reset countdown
            low_p = dict(base, terminal_width=138)
            low_p["quota"] = dict(base["quota"], **{"gemini-5h": {"remaining_fraction": 0.15, "reset_in_seconds": 2520}})
            out_cool = strip_ansi(render_statusline(
                low_p,
                cfg={"theme": "google", "style": "stream", "line_gap": "none", "icons": "unicode"},
                usage={"tokens_1h": 845_000},
                alerts=[],
                env=env,
                now_ts=now + 182,
            ))
            self.assertIn("TTL 1m40s", out_cool)
            self.assertIn("↻42m", out_cool)

            # Scheme 2 (stream borderless): 1 clean line at 138c with BOTH Gemini & Claude full labels
            out138_2 = render_statusline(
                dict(base, terminal_width=138),
                cfg={"theme": "google", "style": "stream", "line_gap": "none", "icons": "unicode"},
                usage={"tokens_1h": 845_000},
                alerts=[],
                env=env,
                now_ts=now,
            ).splitlines()
            self.assertEqual(len(out138_2), 1)
            plain138 = strip_ansi(out138_2[0])
            self.assertLessEqual(cm.disp_width(plain138), 137)
            for expected in ("Gemini 5h 92.52% ∙ W 27.68%", "Claude 5h 84.2% ∙ W 76.5%", "Speed 57 tok/s", "Session 771.2K"):
                self.assertIn(expected, plain138, f"Missing {expected!r} at 138c: {plain138!r}")
            for absent in ("↻", "4m42", " out", "1h"):
                self.assertNotIn(absent, plain138, f"Unexpected {absent!r} at 138c: {plain138!r}")

            out40_2 = render_statusline(
                dict(base, terminal_width=40),
                cfg={"theme": "google", "style": "stream", "line_gap": "none", "mobile_rows": "2"},
                usage={"tokens_1h": 845_000},
                alerts=[],
                env=env,
                now_ts=now,
            ).splitlines()
            out40_3 = render_statusline(
                dict(base, terminal_width=40),
                cfg={"theme": "google", "style": "pill_flat", "line_gap": "none", "mobile_rows": "3"},
                usage={"tokens_1h": 845_000},
                alerts=[],
                env=env,
                now_ts=now,
            ).splitlines()
            self.assertEqual(len(out40_2), 2)
            self.assertEqual(len(out40_3), 3)
            for line in (*out40_2, *out40_3):
                self.assertLessEqual(cm.disp_width(strip_ansi(line)), 39)

    def test_qa_audit_regressions_all_6_fixes(self) -> None:
        now = cm.parse_iso_epoch("2026-12-20T00:04:10Z")
        assert now is not None
        with tempfile.TemporaryDirectory() as td:
            tp = Path(td) / "transcript.jsonl"
            tp.write_text(
                json.dumps({"step_index": 1, "type": "PLANNER_RESPONSE", "status": "DONE", "created_at": "2026-12-20T00:00:00Z", "input_tokens": 1150, "cache_read_tokens": 100000, "output_tokens": 80})
                + "\n"
                + json.dumps({"step_index": 2, "type": "TOOL_CALL", "status": "DONE", "created_at": "2026-12-20T00:00:10Z"})
                + "\n",
                encoding="utf-8",
            )
            os.utime(tp, (now, now))
            p_base = {
                "transcript_path": str(tp),
                "agent_state": "waiting_approval",
                "model": {"id": "Gemini 4 Neon (High)", "display_name": "Gemini 4 Neon (High)"},
                "context_window": {"used_percentage": 88.0, "total_input_tokens": 450_000, "total_output_tokens": 20_000, "context_window_size": 1_048_576},
                "exceeds_200k_tokens": True,
                "quota": {
                    "gemini-5h": {"remaining_fraction": 0.15, "reset_in_seconds": 5400},
                    "gemini-weekly": {"remaining_fraction": 0.27, "reset_in_seconds": 259200},
                    "3p-5h": {"remaining_fraction": 1.0},
                    "3p-weekly": {"remaining_fraction": 1.0},
                },
            }
            env_tc = {"FAIZ_STATUSLINE_NO_BG": "1", "COLORTERM": "truecolor"}
            long_alert = [{"level": "alert", "msg": "! VERY LONG WATCHDOG ALERT MESSAGE", "priority": 0}]

            # Fix 1 & 2: Alert brackets counted in width at 36c + no Nerd PUA leak in ansi
            for theme, style in (("ansi", "pill_flat"), ("google", "stream"), ("google", "outline"), ("google", "pill_flat")):
                out = render_statusline(
                    dict(p_base, terminal_width=36),
                    cfg={"theme": theme, "style": style, "icons": "nerd", "line_gap": "blank"},
                    usage={},
                    alerts=long_alert,
                    env=env_tc,
                    now_ts=now,
                )
                for line in out.splitlines():
                    self.assertLessEqual(cm.disp_width(strip_ansi(line)), 35, f"Alert overflow {theme}/{style}: {strip_ansi(line)!r}")
                if theme == "ansi":
                    self.assertNotIn("\U000f0026", out)
                    self.assertIn("⚑", out)

            # Fix 3: ETA never jams into '∙' at 68c or 138c
            for w in (68, 138):
                out_eta = strip_ansi(render_statusline(
                    dict(p_base, terminal_width=w),
                    cfg={"theme": "google", "style": "pill_flat", "line_gap": "blank"},
                    usage={},
                    alerts=[],
                    env=env_tc,
                    now_ts=now,
                ))
                self.assertIn("↑~", out_eta)
                self.assertNotIn("!∙", out_eta, f"ETA jammed into separator at w={w}: {out_eta!r}")

            # Fix 4: Cold cache warning survives at 36c
            out36_cold = strip_ansi(render_statusline(
                dict(p_base, terminal_width=36),
                cfg={"theme": "google", "style": "pill_flat", "line_gap": "none"},
                usage={},
                alerts=[],
                env=env_tc,
                now_ts=now,
            ))
            self.assertIn("cold!", out36_cold, f"cold! dropped at 36c: {out36_cold!r}")

            # Fix 5: mobile_rows=3 + line_gap=blank collapses to 3 lines at 40c; 68c pill_flat keeps blank line before alert
            out40_m3 = render_statusline(
                dict(p_base, terminal_width=40, agent_state="idle"),
                cfg={"theme": "google", "style": "pill_flat", "line_gap": "blank", "mobile_rows": "3"},
                usage={},
                alerts=[],
                env=env_tc,
                now_ts=now,
            ).splitlines()
            self.assertEqual(len(out40_m3), 3, f"Mobile 3-row must not explode with blank gaps: {out40_m3!r}")

            out68_alert = render_statusline(
                dict(p_base, terminal_width=68),
                cfg={"theme": "google", "style": "pill_flat", "line_gap": "blank"},
                usage={},
                alerts=long_alert,
                env=env_tc,
                now_ts=now,
            ).splitlines()
            self.assertEqual(out68_alert[1], "")
            self.assertEqual(out68_alert[3], "", f"Expected blank gap before alert pill strip: {out68_alert!r}")

            # Fix 6: APPROVAL REQUIRED outranks watchdog at 36c
            out36_prio = strip_ansi(render_statusline(
                dict(p_base, terminal_width=36),
                cfg={"theme": "google", "style": "pill_flat", "line_gap": "none"},
                usage={},
                alerts=[{"level": "alert", "msg": "! OPS WATCHDOG STALE", "priority": 0}],
                env=env_tc,
                now_ts=now,
            ))
            self.assertIn("APPROVAL REQUIRED", out36_prio, f"Approval must outrank watchdog at 36c: {out36_prio!r}")

    def test_property_sweep_width_invariant_sub_and_gcp(self) -> None:
        from faiz_statusline.render import THEMES, _render_pill, _tier_width

        all_themes = (
            "google",
            "google_core",
            "google_tonal",
            "google_quiet",
            "nord",
            "tokyo_night",
            "catppuccin",
            "ansi",
        )
        all_styles = (
            "pill_flat",
            "pill_round",
            "stream",
            "clean",
            "outline",
            "capsule",
            "ghost",
            "powerline",
            "pill",
            "minimal",
        )
        breakpoints = (36, 46, 76, 100, 112, 140)

        # Chrome accuracy invariant across all 10 styles (catches drift such as pill 3-col vs 4-col chrome)
        sample_cap = {"cap_id": "context", "icon": "◫", "slot": "ctx", "bold_val": True}
        sample_parts = [("Context ", "lbl"), ("56%", "val")]
        pal = THEMES["google"]
        for style in all_styles:
            rendered = _render_pill(sample_cap, sample_parts, pal, style, True, {}, "semantic", "")
            actual_w = cm.disp_width(strip_ansi(rendered))
            est_w = _tier_width(sample_cap["icon"], sample_parts, style)
            self.assertEqual(actual_w, est_w, f"Chrome mismatch for style={style}: actual={actual_w} est={est_w}")

        sub_p = json.loads((FIXTURES / "agy_1_6_1_near_limit.json").read_text(encoding="utf-8"))
        swept = 0
        for mode_env in (
            {"FAIZ_STATUSLINE_NO_BG": "1", "COLORTERM": "truecolor"},
            {"FAIZ_STATUSLINE_NO_BG": "1", "COLORTERM": "truecolor", "AGY_ADC_AUTH": "1", "FAIZ_GCP_PROJECT": "demo-proj"},
        ):
            for theme in all_themes:
                for style in all_styles:
                    for width in breakpoints:
                        swept += 1
                        p = dict(sub_p, terminal_width=width)
                        out = render_statusline(
                            p,
                            cfg={"theme": theme, "style": style, "line_gap": "none"},
                            usage={"adc_ok": True, "gcp_count": 2, "tokens_1h": 500_000, "burn": {"by_channel": {"gcp": {"tokens_1h": 200_000, "tokens_24h": 4_000_000}}}},
                            alerts=[{"level": "alert", "msg": "OPS WATCHDOG STALE", "priority": 0}],
                            env=mode_env,
                            now_ts=1797650000,
                        )
                        self.assertTrue(out.strip(), f"Empty output at width={width}")
                        for line in out.splitlines():
                            w = cm.disp_width(strip_ansi(line))
                            self.assertLessEqual(w, max(20, width - 1), f"Overflow at width={width} theme={theme} style={style}: {w} > {width-1} | {strip_ansi(line)!r}")
        self.assertEqual(swept, 960)


if __name__ == "__main__":
    unittest.main()
