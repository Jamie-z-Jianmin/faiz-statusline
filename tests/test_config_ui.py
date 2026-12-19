"""Tests for zero-dep interactive setup configurator (`faiz-statusline setup` / `config -i`)."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import io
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
from faiz_statusline.__main__ import main
from faiz_statusline.config import (
    CAPSULE_COLOR_KEYS,
    DEFAULT_CONFIG,
    MODULE_KEYS,
    format_config_card,
    infer_preset,
)
from faiz_statusline.config_ui import (
    CAPSULE_COLOR_CYCLE,
    CAPSULE_MENU_KEYS,
    COLOR_MODE_CYCLE,
    ICON_CYCLE,
    LINE_GAP_CYCLE,
    MOBILE_ROWS_CYCLE,
    QUOTA_PRECISION_CYCLE,
    STYLE_CYCLE,
    THEME_CYCLE,
    apply_setup_key,
    create_setup_state,
    render_setup_screen,
    run_setup_ui,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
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


class TestConfigUI(unittest.TestCase):
    def _assert_screen_invariants(self, screen: str, width: int, ctx: str, *, expect_color: bool) -> None:
        if expect_color:
            self.assertIn("\x1b[", screen, f"Expected ANSI escapes in {ctx}")
        else:
            self.assertNotIn("\x1b[", screen, f"Unexpected ANSI escapes in plain {ctx}")
        plain = _strip_ansi(screen)
        for bad in FORBIDDEN_GLYPHS:
            self.assertNotIn(bad, plain, f"Forbidden glyph {bad!r} in {ctx}")
        lines = plain.splitlines()
        self.assertGreaterEqual(len(lines), 10, f"Screen too short in {ctx}: {len(lines)} lines")
        for line in lines:
            w = cm.disp_width(line)
            self.assertLessEqual(w, width, f"Overflow in {ctx}: {w} > {width} | {line!r}")
            for ch in line:
                if _is_cjk(ch):
                    continue
                eaw = unicodedata.east_asian_width(ch)
                self.assertIn(
                    eaw,
                    ("N", "Na"),
                    f"Non-CJK glyph {ch!r} (U+{ord(ch):04X}) has eaw={eaw!r} in {ctx}",
                )

    def test_apply_setup_key_all_quick_settings_cycles(self) -> None:
        st0 = create_setup_state(DEFAULT_CONFIG)
        orig_snapshot = deepcopy(st0)

        # 1: Preset pills <-> stream
        st, act = apply_setup_key(st0, "1")
        self.assertEqual(act, "continue")
        self.assertEqual(infer_preset(st["cfg"]), "stream")
        self.assertTrue(st["dirty"])
        # Purity check: original state must not be mutated
        self.assertEqual(st0, orig_snapshot)

        st, act = apply_setup_key(st, "1")
        self.assertEqual(act, "continue")
        self.assertEqual(infer_preset(st["cfg"]), "pills")

        # 2: Language en <-> zh (live switch)
        st, act = apply_setup_key(st, "2")
        self.assertEqual(act, "continue")
        self.assertEqual(st["cfg"]["language"], "zh")
        self.assertIn("界面语言", st["status_msg"])
        st, _ = apply_setup_key(st, "2")
        self.assertEqual(st["cfg"]["language"], "en")
        self.assertIn("Language", st["status_msg"])

        # 3: Theme full cycle
        seen_themes = [st["cfg"]["theme"]]
        for _ in range(len(THEME_CYCLE)):
            st, act = apply_setup_key(st, "3")
            self.assertEqual(act, "continue")
            seen_themes.append(st["cfg"]["theme"])
        self.assertEqual(tuple(seen_themes[:-1]), THEME_CYCLE)
        self.assertEqual(seen_themes[-1], THEME_CYCLE[0])

        # 4: Style full cycle (starting from stream to verify exact sequence)
        st_style = create_setup_state({**DEFAULT_CONFIG, "style": "stream"})
        seen_styles = [st_style["cfg"]["style"]]
        for _ in range(len(STYLE_CYCLE)):
            st_style, act = apply_setup_key(st_style, "4")
            self.assertEqual(act, "continue")
            seen_styles.append(st_style["cfg"]["style"])
        self.assertEqual(tuple(seen_styles[:-1]), STYLE_CYCLE)
        self.assertEqual(seen_styles[-1], STYLE_CYCLE[0])

        # 5: Icons cycle
        seen_icons = [st["cfg"]["icons"]]
        for _ in range(len(ICON_CYCLE)):
            st, _ = apply_setup_key(st, "5")
            seen_icons.append(st["cfg"]["icons"])
        self.assertEqual(tuple(seen_icons[:-1]), ICON_CYCLE)

        # 6: Color Mode toggle
        seen_cm = [st["cfg"]["color_mode"]]
        for _ in range(len(COLOR_MODE_CYCLE)):
            st, _ = apply_setup_key(st, "6")
            seen_cm.append(st["cfg"]["color_mode"])
        self.assertEqual(tuple(seen_cm[:-1]), COLOR_MODE_CYCLE)

        # 7: Line Gap cycle (from none -> blank -> rule -> none)
        st_lg = create_setup_state({**DEFAULT_CONFIG, "line_gap": "none"})
        seen_lg = [st_lg["cfg"]["line_gap"]]
        for _ in range(len(LINE_GAP_CYCLE)):
            st_lg, _ = apply_setup_key(st_lg, "7")
            seen_lg.append(st_lg["cfg"]["line_gap"])
        self.assertEqual(tuple(seen_lg[:-1]), LINE_GAP_CYCLE)

        # 8: Mobile Rows toggle
        seen_mr = [st["cfg"]["mobile_rows"]]
        for _ in range(len(MOBILE_ROWS_CYCLE)):
            st, _ = apply_setup_key(st, "8")
            seen_mr.append(st["cfg"]["mobile_rows"])
        self.assertEqual(tuple(seen_mr[:-1]), MOBILE_ROWS_CYCLE)

        # 9: Quota Precision cycle
        seen_qp = [st["cfg"]["quota_precision"]]
        for _ in range(len(QUOTA_PRECISION_CYCLE)):
            st, _ = apply_setup_key(st, "9")
            seen_qp.append(st["cfg"]["quota_precision"])
        self.assertEqual(tuple(seen_qp[:-1]), QUOTA_PRECISION_CYCLE)

    def test_apply_setup_key_modules_and_colors_submenus_reset_save_quit(self) -> None:
        st = create_setup_state(DEFAULT_CONFIG)

        # Enter modules sub-mode and toggle each module 1..5 off then back on via 0
        st, act = apply_setup_key(st, "m")
        self.assertEqual(act, "continue")
        self.assertEqual(st["mode"], "modules")
        for i, mk in enumerate(MODULE_KEYS, start=1):
            st, act = apply_setup_key(st, str(i))
            self.assertEqual(act, "continue")
            self.assertFalse(st["cfg"]["modules"][mk], f"Expected {mk} toggled off")
        # Re-enable all with '0'
        st, act = apply_setup_key(st, "0")
        self.assertEqual(act, "continue")
        self.assertTrue(all(st["cfg"]["modules"][mk] for mk in MODULE_KEYS))
        # Toggle selected via Space after DOWN
        st, _ = apply_setup_key(st, "DOWN")
        st, _ = apply_setup_key(st, " ")
        self.assertFalse(st["cfg"]["modules"][MODULE_KEYS[st["selected_mod"]]])
        # Exit modules sub-mode with Esc
        st, act = apply_setup_key(st, "\x1b")
        self.assertEqual(act, "continue")
        self.assertEqual(st["mode"], "main")

        # Enter capsule colors sub-mode, cycle capsules 1..6 and verify full cycle + 'x' clear
        st, act = apply_setup_key(st, "k")
        self.assertEqual(act, "continue")
        self.assertEqual(st["mode"], "colors")
        for i in range(1, 7):
            ck = CAPSULE_MENU_KEYS[i - 1]
            st, act = apply_setup_key(st, str(i))
            self.assertEqual(act, "continue")
            self.assertEqual(st["cfg"]["capsule_colors"][ck], CAPSULE_COLOR_CYCLE[1])
        # Cycle capsule 1 all the way around back to blue
        for _ in range(len(CAPSULE_COLOR_CYCLE)):
            st, _ = apply_setup_key(st, "1")
        self.assertEqual(st["cfg"]["capsule_colors"][CAPSULE_MENU_KEYS[0]], CAPSULE_COLOR_CYCLE[1])
        # Clear all with 'x'
        st, act = apply_setup_key(st, "x")
        self.assertEqual(act, "continue")
        self.assertEqual(st["cfg"]["capsule_colors"], {k: "auto" for k in CAPSULE_COLOR_KEYS})
        # Return to main via Enter
        st, act = apply_setup_key(st, "\r")
        self.assertEqual(act, "continue")
        self.assertEqual(st["mode"], "main")

        # Mutate then reset via 'r'
        st, _ = apply_setup_key(st, "2")  # zh
        st, _ = apply_setup_key(st, "3")  # google_core
        st, act = apply_setup_key(st, "r")
        self.assertEqual(act, "continue")
        self.assertEqual(st["cfg"], DEFAULT_CONFIG)
        self.assertTrue(st["dirty"])

        # Save keys: 's' and Enter in main mode
        _, act_s = apply_setup_key(st, "s")
        _, act_enter = apply_setup_key(st, "\r")
        self.assertEqual(act_s, "save")
        self.assertEqual(act_enter, "save")

        # Quit keys: 'q', Esc, Ctrl+C in main mode
        for qk in ("q", "\x1b", "\x03"):
            _, act_q = apply_setup_key(st, qk)
            self.assertEqual(act_q, "quit", f"Expected quit for {qk!r}")

    def test_render_setup_screen_en_and_zh_across_widths_and_modes(self) -> None:
        st = create_setup_state(DEFAULT_CONFIG)
        for lang, expected_title in (("en", "Faiz StatusLine Setup"), ("zh", "Faiz 状态栏交互配置中心")):
            cfg = deepcopy(DEFAULT_CONFIG)
            cfg["language"] = lang
            cfg["capsule_colors"]["gemini"] = "green"
            cfg["modules"]["speed"] = False
            for width in (48, 76, 88, 120):
                for mode in ("main", "modules", "colors"):
                    for use_color in (False, True):
                        screen = render_setup_screen(
                            cfg,
                            width=width,
                            selected_mod=1,
                            status_msg="Theme -> nord" if lang == "en" else "主题配色 -> nord",
                            use_color=use_color,
                            mode=mode,
                            dirty=True,
                        )
                        self._assert_screen_invariants(
                            screen,
                            width,
                            f"lang={lang} w={width} mode={mode} color={use_color}",
                            expect_color=use_color,
                        )
                        plain = _strip_ansi(screen)
                        self.assertIn(expected_title, plain)
                        self.assertIn(f"({min(width, 138)}c)", plain)
                        self.assertIn(f"({min(width, 76)}c)", plain)

        # Live switch pressing '2' flips UI language immediately
        st_zh, _ = apply_setup_key(st, "2")
        plain_zh = _strip_ansi(render_setup_screen(st_zh["cfg"], width=88, status_msg=st_zh["status_msg"], use_color=False))
        self.assertIn("Faiz 状态栏交互配置中心", plain_zh)
        self.assertIn("实时预览", plain_zh)

    def test_non_tty_returns_exit_code_2_cleanly(self) -> None:
        for runner in (
            lambda: run_setup_ui(),
            lambda: main(["setup"]),
            lambda: main(["config", "-i"]),
        ):
            out_buf = io.StringIO()
            err_buf = io.StringIO()
            with patch.object(sys.stdin, "isatty", return_value=False), patch.object(sys.stdout, "isatty", return_value=False):
                with redirect_stdout(out_buf), redirect_stderr(err_buf):
                    rc = runner()
            self.assertEqual(rc, 2)
            combined = out_buf.getvalue() + err_buf.getvalue()
            self.assertIn("Interactive setup requires a TTY", combined)
            self.assertIn("faiz-statusline config --help", combined)

    def test_config_card_footer_guide_en_and_zh(self) -> None:
        en_card = _strip_ansi(format_config_card(DEFAULT_CONFIG, width=88, color=False))
        self.assertIn("Tip: faiz-statusline setup (interactive) ∙ --lang zh ∙ --preset pills|stream", en_card)

        zh_cfg = {**DEFAULT_CONFIG, "language": "zh"}
        zh_card = _strip_ansi(format_config_card(zh_cfg, width=88, color=False))
        self.assertIn("提示: faiz-statusline setup (交互配置) ∙ --lang en ∙ --preset pills|stream", zh_card)

    def test_run_setup_ui_saves_and_restores_termios_on_save_and_interrupt(self) -> None:
        import json as _json
        import faiz_statusline.config_ui as cui

        with tempfile.TemporaryDirectory() as td:
            cfg_p = Path(td) / "cfg.json"
            fake_attrs = [1, 2, 3]

            # Save path: press '1' (stream), '2' (zh), 's' (save)
            keys = iter(["1", "2", "s"])
            out_buf = io.StringIO()
            with (
                redirect_stdout(out_buf),
                patch.object(sys.stdin, "isatty", return_value=True),
                patch.object(out_buf, "isatty", return_value=True),
                patch.object(sys.stdin, "fileno", return_value=0),
                patch.object(cui.termios, "tcgetattr", return_value=fake_attrs),
                patch.object(cui.termios, "tcsetattr") as mock_set,
                patch.object(cui.tty, "setcbreak"),
                patch.object(cui, "_read_key", side_effect=lambda _fd: next(keys)),
            ):
                rc = run_setup_ui(config_path=cfg_p)
            self.assertEqual(rc, 0)
            mock_set.assert_called_once()
            self.assertEqual(mock_set.call_args[0][2], fake_attrs)
            saved = _json.loads(cfg_p.read_text(encoding="utf-8"))
            self.assertEqual(saved["style"], "stream")
            self.assertEqual(saved["language"], "zh")

            # Interrupt path: mutate then KeyboardInterrupt -> no save, termios still restored
            out_buf2 = io.StringIO()
            seq = iter(["3", KeyboardInterrupt()])

            def _next_or_raise(_fd: int) -> str:
                v = next(seq)
                if isinstance(v, BaseException):
                    raise v
                return v

            with (
                redirect_stdout(out_buf2),
                patch.object(sys.stdin, "isatty", return_value=True),
                patch.object(out_buf2, "isatty", return_value=True),
                patch.object(sys.stdin, "fileno", return_value=0),
                patch.object(cui.termios, "tcgetattr", return_value=fake_attrs),
                patch.object(cui.termios, "tcsetattr") as mock_set2,
                patch.object(cui.tty, "setcbreak"),
                patch.object(cui, "_read_key", side_effect=_next_or_raise),
            ):
                rc2 = run_setup_ui(config_path=cfg_p)
            self.assertEqual(rc2, 0)
            mock_set2.assert_called_once()
            still_saved = _json.loads(cfg_p.read_text(encoding="utf-8"))
            self.assertEqual(still_saved["theme"], "google")

    def test_config_ui_not_imported_on_non_interactive_cli_paths(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg_p = Path(td) / "cfg.json"
            code = (
                f"import sys, os; sys.path.insert(0, {str(SRC_DIR)!r}); "
                f"os.environ['FAIZ_STATUSLINE_CONFIG'] = {str(cfg_p)!r}; "
                "from faiz_statusline.__main__ import main; "
                "assert main(['config', '--json']) == 0; "
                "assert 'faiz_statusline.config_ui' not in sys.modules, 'config_ui eagerly imported!'"
            )
            proc = subprocess.run([sys.executable, "-S", "-c", code], capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)


if __name__ == "__main__":
    unittest.main()
