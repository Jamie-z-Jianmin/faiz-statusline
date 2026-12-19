"""Zero-dependency interactive terminal configurator (`faiz-statusline setup` / `config -i`).

# Sunset When: Antigravity CLI (`agy`) natively ships an interactive statusLine configurator.
"""

from __future__ import annotations

from copy import deepcopy
import os
from pathlib import Path
import re
import select
import shutil
import sys
import termios
import tty
from typing import Any, Mapping, Optional

from . import _core_math as cm
from .config import (
    CAPSULE_COLOR_KEYS,
    DEFAULT_CONFIG,
    MODULE_KEYS,
    PRESET_OVERRIDES,
    VALID_CAPSULE_COLOR_TOKENS,
    _card_palette,
    _card_section_rule,
    _render_card_line,
    infer_preset,
    load_config,
    normalize_config,
    save_config,
)
from .render import render_statusline

MIN_SETUP_WIDTH = 48
MAX_SETUP_WIDTH = 138
DEFAULT_SETUP_WIDTH = 88

THEME_CYCLE = (
    "google",
    "google_core",
    "google_tonal",
    "google_quiet",
    "nord",
    "tokyo_night",
    "catppuccin",
    "ansi",
)
STYLE_CYCLE = (
    "stream",
    "pill_flat",
    "pill_round",
    "clean",
    "outline",
    "capsule",
    "ghost",
    "powerline",
    "pill",
    "minimal",
)
ICON_CYCLE = ("unicode", "nerd", "ascii")
COLOR_MODE_CYCLE = ("semantic", "row")
LINE_GAP_CYCLE = ("none", "blank", "rule")
MOBILE_ROWS_CYCLE = ("2", "3")
QUOTA_PRECISION_CYCLE = ("exact", "1dp", "int")
CAPSULE_MENU_KEYS = ("context", "cache", "speed", "gemini", "claude", "sessions", "gcp", "agent")
CAPSULE_COLOR_CYCLE = VALID_CAPSULE_COLOR_TOKENS

_MAIN_ITEM_COUNT = 11  # 1..9 quick settings + m (modules) + k (capsule colors)
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

_DEMO_PAYLOAD: dict[str, Any] = {
    "model": {"id": "Gemini 4 Neon (High)", "display_name": "Gemini 4 Neon (High)", "effort": "high"},
    "agent_state": "idle",
    "context_window": {
        "used_percentage": 35.0,
        "total_input_tokens": 179_200,
        "total_output_tokens": 8_200,
        "context_window_size": 1_048_576,
        "current_usage": {"input_tokens": 18_000, "cache_read_input_tokens": 150_000},
    },
    "exceeds_200k_tokens": False,
    "quota": {
        "gemini-5h": {"remaining_fraction": 0.82, "reset_in_seconds": 10800},
        "gemini-weekly": {"remaining_fraction": 0.68, "reset_in_seconds": 259200},
        "3p-5h": {"remaining_fraction": 0.96, "reset_in_seconds": 14400},
        "3p-weekly": {"remaining_fraction": 0.91, "reset_in_seconds": 432000},
    },
}
_DEMO_USAGE: dict[str, Any] = {"tokens_1h": 640_000, "sub_count": 2, "gcp_count": 0}
_DEMO_NOW_TS = 1797650000

_UI_EN: dict[str, str] = {
    "title": "Faiz StatusLine Setup",
    "saved_tag": "[saved]",
    "unsaved_tag": "[unsaved]",
    "sec_preview": "Live Preview",
    "lbl_desktop": "Desktop",
    "lbl_split": "Split",
    "sec_settings": "Quick Settings (press key to cycle)",
    "sec_submenus": "Sub-Menus & Actions",
    "sec_modules": "Modules (1-5 toggle, 0 all on, b/Enter back)",
    "sec_colors": "Capsule Colors (1-8 cycle, x clear, b/Enter back)",
    "row_1": "Preset",
    "row_2": "Language",
    "row_3": "Theme",
    "row_4": "Style",
    "row_5": "Icons",
    "row_6": "Color Mode",
    "row_7": "Line Gap",
    "row_8": "Mobile Rows",
    "row_9": "Quota Prec.",
    "row_m": "Modules",
    "row_k": "Colors",
    "all_auto": "all auto",
    "on": "ON",
    "off": "OFF",
    "hint_main": "[r] Reset  [s/Enter] Save & exit  [q/Esc] Quit without saving",
    "hint_modules": "[1-5] Toggle  [0] All on  [b/Esc/Enter] Back  [s] Save  [q] Quit",
    "hint_colors": "[1-8] Cycle  [x] Clear all  [b/Esc/Enter] Back  [s] Save  [q] Quit",
    "msg_preset": "Preset -> {val}",
    "msg_lang": "Language -> {val}",
    "msg_theme": "Theme -> {val}",
    "msg_style": "Style -> {val}",
    "msg_icons": "Icons -> {val}",
    "msg_color_mode": "Color Mode -> {val}",
    "msg_line_gap": "Line Gap -> {val}",
    "msg_mobile_rows": "Mobile Rows -> {val}",
    "msg_quota_precision": "Quota Precision -> {val}",
    "msg_reset": "Reset to defaults (press s or Enter to save)",
    "msg_enter_modules": "Modules sub-mode: press 1-5 to toggle",
    "msg_enter_colors": "Capsule colors sub-mode: press 1-8 to cycle, x to clear",
    "msg_back": "Back to main menu",
    "msg_mod_toggle": "Module {mod} -> {val}",
    "msg_mod_all_on": "All modules enabled",
    "msg_cap_color": "Capsule {cap} -> {val}",
    "msg_cap_clear": "All capsule colors reset to auto",
    "msg_saved": "Configuration saved",
    "msg_quit": "Quit without saving",
    "msg_unknown": "Keys: 1-9 cycle, m modules, k colors, r reset, s/Enter save, q/Esc quit",
    "cli_saved": "Saved statusline configuration.",
    "cli_cancelled": "Cancelled (no changes saved).",
}

_UI_ZH: dict[str, str] = {
    "title": "Faiz 状态栏交互配置中心",
    "saved_tag": "[已保存]",
    "unsaved_tag": "[未保存]",
    "sec_preview": "实时预览",
    "lbl_desktop": "桌面宽屏",
    "lbl_split": "分屏视图",
    "sec_settings": "快捷配置 (按数字键即时切换)",
    "sec_submenus": "子菜单与操作",
    "sec_modules": "显示模块 (1-5 开关, 0 全开, b/Enter 返回)",
    "sec_colors": "胶囊配色 (1-8 循环, x 清空, b/Enter 返回)",
    "row_1": "预设方案",
    "row_2": "界面语言",
    "row_3": "主题配色",
    "row_4": "胶囊外观",
    "row_5": "图标风格",
    "row_6": "着色模式",
    "row_7": "行间呼吸",
    "row_8": "移动行数",
    "row_9": "配额精度",
    "row_m": "显示模块",
    "row_k": "胶囊配色",
    "all_auto": "全部自动",
    "on": "开",
    "off": "关",
    "hint_main": "[r] 恢复默认  [s/Enter] 保存并退出  [q/Esc] 放弃退出",
    "hint_modules": "[1-5] 开关  [0] 全开  [b/Esc/Enter] 返回  [s] 保存  [q] 退出",
    "hint_colors": "[1-8] 换色  [x] 全部清空  [b/Esc/Enter] 返回  [s] 保存  [q] 退出",
    "msg_preset": "预设方案 -> {val}",
    "msg_lang": "界面语言 -> {val}",
    "msg_theme": "主题配色 -> {val}",
    "msg_style": "胶囊外观 -> {val}",
    "msg_icons": "图标风格 -> {val}",
    "msg_color_mode": "着色模式 -> {val}",
    "msg_line_gap": "行间呼吸 -> {val}",
    "msg_mobile_rows": "移动行数 -> {val}",
    "msg_quota_precision": "配额精度 -> {val}",
    "msg_reset": "已恢复默认配置 (按 s 或 Enter 保存)",
    "msg_enter_modules": "模块开关模式: 按 1-5 切换",
    "msg_enter_colors": "胶囊配色模式: 按 1-8 循环, x 清空",
    "msg_back": "已返回主菜单",
    "msg_mod_toggle": "模块 {mod} -> {val}",
    "msg_mod_all_on": "已开启全部模块",
    "msg_cap_color": "胶囊 {cap} -> {val}",
    "msg_cap_clear": "已重置全部胶囊配色为 auto",
    "msg_saved": "已保存配置",
    "msg_quit": "已放弃更改并退出",
    "msg_unknown": "按键说明: 1-9 切换, m 模块, k 配色, r 重置, s/Enter 保存, q/Esc 退出",
    "cli_saved": "已保存状态栏配置.",
    "cli_cancelled": "已取消 (未保存更改).",
}


def _ui_labels(cfg: Mapping[str, Any]) -> dict[str, str]:
    return _UI_ZH if cfg.get("language") == "zh" else _UI_EN


def _cycle_next(values: tuple[str, ...], current: str, *, aliases: Optional[Mapping[str, str]] = None) -> str:
    cur = aliases.get(current, current) if aliases else current
    try:
        idx = values.index(cur)
    except ValueError:
        return values[0]
    return values[(idx + 1) % len(values)]


def create_setup_state(cfg: Optional[Mapping[str, Any]] = None) -> dict[str, Any]:
    """Create a fresh immutable-friendly setup UI state dictionary."""
    base = normalize_config(dict(cfg)) if cfg is not None else deepcopy(DEFAULT_CONFIG)
    return {
        "cfg": base,
        "mode": "main",
        "selected_mod": 0,
        "status_msg": "",
        "dirty": False,
    }


def _apply_main_setting(cfg: dict[str, Any], idx: int) -> str:
    """Apply quick setting index 0..8 to `cfg` in place and return localized status message."""
    if idx == 0:
        cur_preset = infer_preset(cfg)
        if cur_preset == "pills":
            target = "stream"
        elif cur_preset == "stream":
            target = "pills"
        else:
            target = "pills" if cfg.get("style") == "stream" else "stream"
        cfg.update(PRESET_OVERRIDES[target])
        return _ui_labels(cfg)["msg_preset"].format(val=target)
    if idx == 1:
        cfg["language"] = "zh" if cfg.get("language") != "zh" else "en"
        return _ui_labels(cfg)["msg_lang"].format(val=cfg["language"])
    if idx == 2:
        cfg["theme"] = _cycle_next(THEME_CYCLE, str(cfg.get("theme", "google")), aliases={"gm3": "google"})
        return _ui_labels(cfg)["msg_theme"].format(val=cfg["theme"])
    if idx == 3:
        cfg["style"] = _cycle_next(STYLE_CYCLE, str(cfg.get("style", "pill_flat")))
        return _ui_labels(cfg)["msg_style"].format(val=cfg["style"])
    if idx == 4:
        cfg["icons"] = _cycle_next(ICON_CYCLE, str(cfg.get("icons", "unicode")))
        return _ui_labels(cfg)["msg_icons"].format(val=cfg["icons"])
    if idx == 5:
        cfg["color_mode"] = _cycle_next(COLOR_MODE_CYCLE, str(cfg.get("color_mode", "semantic")))
        return _ui_labels(cfg)["msg_color_mode"].format(val=cfg["color_mode"])
    if idx == 6:
        cfg["line_gap"] = _cycle_next(LINE_GAP_CYCLE, str(cfg.get("line_gap", "blank")))
        return _ui_labels(cfg)["msg_line_gap"].format(val=cfg["line_gap"])
    if idx == 7:
        cfg["mobile_rows"] = _cycle_next(MOBILE_ROWS_CYCLE, str(cfg.get("mobile_rows", "2")))
        return _ui_labels(cfg)["msg_mobile_rows"].format(val=cfg["mobile_rows"])
    if idx == 8:
        cfg["quota_precision"] = _cycle_next(QUOTA_PRECISION_CYCLE, str(cfg.get("quota_precision", "exact")))
        return _ui_labels(cfg)["msg_quota_precision"].format(val=cfg["quota_precision"])
    return ""


def apply_setup_key(state: Mapping[str, Any], key: str) -> tuple[dict[str, Any], str]:
    """Pure state transition for interactive setup UI.

    Returns `(new_state, action)` where `action` is `"continue" | "save" | "quit"`.
    """
    ns: dict[str, Any] = {
        "cfg": normalize_config(dict(state.get("cfg", DEFAULT_CONFIG))),
        "mode": str(state.get("mode", "main")),
        "selected_mod": int(state.get("selected_mod", 0)),
        "status_msg": str(state.get("status_msg", "")),
        "dirty": bool(state.get("dirty", False)),
    }
    if ns["mode"] not in ("main", "modules", "colors"):
        ns["mode"] = "main"

    cfg = ns["cfg"]
    t = _ui_labels(cfg)

    if not key:
        return ns, "continue"

    raw_key = key
    low = key.lower() if len(key) == 1 else key

    # Global Ctrl+C / q quits immediately without saving
    if raw_key == "\x03" or low == "q":
        ns["status_msg"] = t["msg_quit"]
        return ns, "quit"

    # Global 's' saves immediately from any mode
    if low == "s":
        ns["status_msg"] = t["msg_saved"]
        return ns, "save"

    mode = ns["mode"]

    if mode == "modules":
        if raw_key in ("\x1b", "\r", "\n") or low in ("b", "m"):
            ns["mode"] = "main"
            ns["selected_mod"] = 9
            ns["status_msg"] = t["msg_back"]
            return ns, "continue"
        if raw_key == "UP":
            ns["selected_mod"] = (ns["selected_mod"] - 1) % len(MODULE_KEYS)
            return ns, "continue"
        if raw_key == "DOWN":
            ns["selected_mod"] = (ns["selected_mod"] + 1) % len(MODULE_KEYS)
            return ns, "continue"
        if raw_key == " ":
            idx = ns["selected_mod"] % len(MODULE_KEYS)
            mk = MODULE_KEYS[idx]
            cfg["modules"][mk] = not bool(cfg["modules"].get(mk, True))
            ns["dirty"] = True
            ns["status_msg"] = t["msg_mod_toggle"].format(mod=mk, val=t["on"] if cfg["modules"][mk] else t["off"])
            return ns, "continue"
        if low == "0":
            for mk in MODULE_KEYS:
                cfg["modules"][mk] = True
            ns["dirty"] = True
            ns["status_msg"] = t["msg_mod_all_on"]
            return ns, "continue"
        if len(raw_key) == 1 and "1" <= raw_key <= str(len(MODULE_KEYS)):
            idx = int(raw_key) - 1
            mk = MODULE_KEYS[idx]
            cfg["modules"][mk] = not bool(cfg["modules"].get(mk, True))
            ns["selected_mod"] = idx
            ns["dirty"] = True
            ns["status_msg"] = t["msg_mod_toggle"].format(mod=mk, val=t["on"] if cfg["modules"][mk] else t["off"])
            return ns, "continue"
        return ns, "continue"

    if mode == "colors":
        if raw_key in ("\x1b", "\r", "\n") or low in ("b", "k"):
            ns["mode"] = "main"
            ns["selected_mod"] = 10
            ns["status_msg"] = t["msg_back"]
            return ns, "continue"
        if raw_key == "UP":
            ns["selected_mod"] = (ns["selected_mod"] - 1) % len(CAPSULE_MENU_KEYS)
            return ns, "continue"
        if raw_key == "DOWN":
            ns["selected_mod"] = (ns["selected_mod"] + 1) % len(CAPSULE_MENU_KEYS)
            return ns, "continue"
        if raw_key == " ":
            idx = ns["selected_mod"] % len(CAPSULE_MENU_KEYS)
            ck = CAPSULE_MENU_KEYS[idx]
            nxt = _cycle_next(CAPSULE_COLOR_CYCLE, str(cfg["capsule_colors"].get(ck, "auto")))
            cfg["capsule_colors"][ck] = nxt
            ns["dirty"] = True
            ns["status_msg"] = t["msg_cap_color"].format(cap=ck, val=nxt)
            return ns, "continue"
        if low == "x":
            cfg["capsule_colors"] = {ck: "auto" for ck in CAPSULE_COLOR_KEYS}
            ns["dirty"] = True
            ns["status_msg"] = t["msg_cap_clear"]
            return ns, "continue"
        if len(raw_key) == 1 and "1" <= raw_key <= str(len(CAPSULE_MENU_KEYS)):
            idx = int(raw_key) - 1
            ck = CAPSULE_MENU_KEYS[idx]
            nxt = _cycle_next(CAPSULE_COLOR_CYCLE, str(cfg["capsule_colors"].get(ck, "auto")))
            cfg["capsule_colors"][ck] = nxt
            ns["selected_mod"] = idx
            ns["dirty"] = True
            ns["status_msg"] = t["msg_cap_color"].format(cap=ck, val=nxt)
            return ns, "continue"
        return ns, "continue"

    # Main mode
    if raw_key == "\x1b":
        ns["status_msg"] = t["msg_quit"]
        return ns, "quit"
    if raw_key in ("\r", "\n"):
        ns["status_msg"] = t["msg_saved"]
        return ns, "save"
    if raw_key == "UP":
        ns["selected_mod"] = (ns["selected_mod"] - 1) % _MAIN_ITEM_COUNT
        return ns, "continue"
    if raw_key == "DOWN":
        ns["selected_mod"] = (ns["selected_mod"] + 1) % _MAIN_ITEM_COUNT
        return ns, "continue"
    if raw_key == " ":
        sel = ns["selected_mod"] % _MAIN_ITEM_COUNT
        if sel < 9:
            ns["status_msg"] = _apply_main_setting(cfg, sel)
            ns["dirty"] = True
        elif sel == 9:
            ns["mode"] = "modules"
            ns["selected_mod"] = 0
            ns["status_msg"] = t["msg_enter_modules"]
        else:
            ns["mode"] = "colors"
            ns["selected_mod"] = 0
            ns["status_msg"] = t["msg_enter_colors"]
        return ns, "continue"
    if len(raw_key) == 1 and "1" <= raw_key <= "9":
        idx = int(raw_key) - 1
        ns["selected_mod"] = idx
        ns["status_msg"] = _apply_main_setting(cfg, idx)
        ns["dirty"] = True
        return ns, "continue"
    if low == "m":
        ns["mode"] = "modules"
        ns["selected_mod"] = 0
        ns["status_msg"] = t["msg_enter_modules"]
        return ns, "continue"
    if low == "k":
        ns["mode"] = "colors"
        ns["selected_mod"] = 0
        ns["status_msg"] = t["msg_enter_colors"]
        return ns, "continue"
    if low == "r":
        ns["cfg"] = deepcopy(DEFAULT_CONFIG)
        ns["selected_mod"] = 0
        ns["dirty"] = True
        ns["status_msg"] = _ui_labels(ns["cfg"])["msg_reset"]
        return ns, "continue"

    ns["status_msg"] = t["msg_unknown"]
    return ns, "continue"


def _resolve_setup_width(width: Optional[int], env: Mapping[str, str]) -> int:
    if width is not None:
        return max(MIN_SETUP_WIDTH, min(int(width), MAX_SETUP_WIDTH))
    col_env = env.get("COLUMNS", "")
    if col_env.isdigit() and int(col_env) > 0:
        cols = int(col_env)
    else:
        try:
            cols = shutil.get_terminal_size((DEFAULT_SETUP_WIDTH, 24)).columns
        except OSError:
            cols = DEFAULT_SETUP_WIDTH
    return max(MIN_SETUP_WIDTH, min(cols, MAX_SETUP_WIDTH))


def _pad_cell_segments(segs: list[tuple[str, str]], cell_w: int, *, rst: str) -> str:
    rendered = _render_card_line(segs, cell_w, rst=rst)
    vis = 0
    for txt, _ in segs:
        vis += cm.disp_width(txt)
    pad = max(0, cell_w - min(vis, cell_w))
    return rendered + (" " * pad)


def render_setup_screen(
    cfg: Mapping[str, Any],
    *,
    width: Optional[int] = None,
    selected_mod: int = 0,
    status_msg: str = "",
    use_color: bool = True,
    mode: str = "main",
    dirty: bool = False,
    env: Optional[Mapping[str, str]] = None,
) -> str:
    """Render deterministic full setup screen with live dual-width statusline preview."""
    active_env = env if env is not None else os.environ
    norm = normalize_config(dict(cfg))
    w = _resolve_setup_width(width, active_env)
    t = _ui_labels(norm)
    ascii_mode = norm["icons"] == "ascii"
    g_star = "*" if ascii_mode else "✦"
    g_ok = "+" if ascii_mode else "✓"
    g_off = "-" if ascii_mode else "✗"
    g_sep = " | " if ascii_mode else " ∙ "

    preview_env = {"COLORTERM": "truecolor", "FAIZ_STATUSLINE_NO_BG": "1"}
    pal, rst = _card_palette(norm["theme"], color=use_color, env=preview_env)

    def _tok_style(tok: str) -> str:
        return pal.get(f"tok_{tok}", pal["val"])

    lines: list[str] = []

    # Top header
    preset = infer_preset(norm)
    title_str = f"{g_star} {t['title']}"
    state_tag = t["unsaved_tag"] if dirty else t["saved_tag"]
    right_tag = f"preset={preset} {state_tag}"
    gap = w - cm.disp_width(title_str) - cm.disp_width(right_tag)
    tag_style = pal["warn"] if dirty else pal["ok"]
    if gap >= 2:
        lines.append(_render_card_line(
            [(title_str, pal["title"]), (" " * gap, ""), (f"preset={preset} ", pal["dim"]), (state_tag, tag_style)],
            w,
            rst=rst,
        ))
    else:
        lines.append(_render_card_line(
            [(title_str, pal["title"]), (g_sep, pal["dim"]), (state_tag, tag_style)],
            w,
            rst=rst,
        ))

    # Live Dual-Width Preview (Desktop + Split)
    lines.append(_card_section_rule(t["sec_preview"], w, pal, rst=rst))
    desktop_w = min(w, 138)
    split_w = min(w, 76)
    for lbl_key, pw in (("lbl_desktop", desktop_w), ("lbl_split", split_w)):
        lines.append(_render_card_line([(f"{t[lbl_key]} ({pw}c):", pal["dim"])], w, rst=rst))
        rendered = render_statusline(
            dict(_DEMO_PAYLOAD, terminal_width=pw),
            cfg=norm,
            usage=_DEMO_USAGE,
            alerts=[],
            env=preview_env,
            now_ts=_DEMO_NOW_TS,
        ).rstrip("\n")
        if not use_color:
            rendered = _ANSI_RE.sub("", rendered)
        for pline in rendered.splitlines():
            lines.append(pline)

    two_col = w >= 76

    if mode == "modules":
        lines.append(_card_section_rule(t["sec_modules"], w, pal, rst=rst))
        mods = norm["modules"]
        for i, mk in enumerate(MODULE_KEYS):
            sel = i == (selected_mod % len(MODULE_KEYS))
            ptr = "> " if sel else "  "
            enabled = bool(mods.get(mk, True))
            badge = f"{g_ok} {t['on']}" if enabled else f"{g_off} {t['off']}"
            badge_st = pal["ok"] if enabled else pal["alert"]
            pad_k = max(1, 12 - cm.disp_width(mk))
            lines.append(_render_card_line(
                [
                    (ptr, pal["accent"] if sel else ""),
                    (f"[{i + 1}] ", pal["accent"]),
                    (mk, pal["val"] if sel else pal["lbl"]),
                    (" " * pad_k, ""),
                    (badge, badge_st),
                ],
                w,
                rst=rst,
            ))
        lines.append(_render_card_line([(t["hint_modules"], pal["dim"])], w, rst=rst))

    elif mode == "colors":
        lines.append(_card_section_rule(t["sec_colors"], w, pal, rst=rst))
        cap_cols = norm["capsule_colors"]
        col_rows: list[list[tuple[str, str]]] = []
        for i, ck in enumerate(CAPSULE_MENU_KEYS):
            sel = i == (selected_mod % len(CAPSULE_MENU_KEYS))
            ptr = "> " if sel else "  "
            val = str(cap_cols.get(ck, "auto"))
            pad_k = max(1, 10 - cm.disp_width(ck))
            val_st = pal["dim"] if val == "auto" else _tok_style(val)
            col_rows.append([
                (ptr, pal["accent"] if sel else ""),
                (f"[{i + 1}] ", pal["accent"]),
                (ck, pal["val"] if sel else pal["lbl"]),
                (" " * pad_k, ""),
                (val, val_st),
            ])
        if two_col:
            col_w = (w - 2) // 2
            half = (len(col_rows) + 1) // 2
            for row_i in range(half):
                left = _pad_cell_segments(col_rows[row_i], col_w, rst=rst)
                right_idx = row_i + half
                if right_idx < len(col_rows):
                    right = _render_card_line(col_rows[right_idx], w - col_w - 2, rst=rst)
                    lines.append(f"{left}  {right}")
                else:
                    lines.append(left.rstrip())
        else:
            for segs in col_rows:
                lines.append(_render_card_line(segs, w, rst=rst))
        lines.append(_render_card_line([(t["hint_colors"], pal["dim"])], w, rst=rst))

    else:
        # Main menu: Quick Settings [1..9]
        lines.append(_card_section_rule(t["sec_settings"], w, pal, rst=rst))
        items: list[tuple[str, str, str, str]] = [
            ("1", t["row_1"], preset, pal["accent"]),
            ("2", t["row_2"], norm["language"], pal["val"]),
            ("3", t["row_3"], norm["theme"], pal["val"]),
            ("4", t["row_4"], norm["style"], pal["val"]),
            ("5", t["row_5"], norm["icons"], pal["val"]),
            ("6", t["row_6"], norm["color_mode"], pal["val"]),
            ("7", t["row_7"], norm["line_gap"], pal["val"]),
            ("8", t["row_8"], norm["mobile_rows"], pal["val"]),
            ("9", t["row_9"], norm["quota_precision"], pal["val"]),
        ]
        lbl_col = 10 if norm["language"] == "zh" else 12
        item_segs: list[list[tuple[str, str]]] = []
        for idx, (kch, lbl, val, vst) in enumerate(items):
            sel = idx == (selected_mod % _MAIN_ITEM_COUNT)
            ptr = "> " if sel else "  "
            pad = max(1, lbl_col - cm.disp_width(lbl))
            item_segs.append([
                (ptr, pal["accent"] if sel else ""),
                (f"[{kch}] ", pal["accent"]),
                (lbl, pal["val"] if sel else pal["lbl"]),
                (" " * pad, ""),
                (val, vst),
            ])
        if two_col:
            col_w = (w - 2) // 2
            left_count = 5
            for row_i in range(left_count):
                left = _pad_cell_segments(item_segs[row_i], col_w, rst=rst)
                right_idx = row_i + left_count
                if right_idx < len(item_segs):
                    right = _render_card_line(item_segs[right_idx], w - col_w - 2, rst=rst)
                    lines.append(f"{left}  {right}")
                else:
                    lines.append(left.rstrip())
        else:
            for segs in item_segs:
                lines.append(_render_card_line(segs, w, rst=rst))

        # Sub-Menus & Actions
        lines.append(_card_section_rule(t["sec_submenus"], w, pal, rst=rst))
        mods = norm["modules"]
        sel_m = (selected_mod % _MAIN_ITEM_COUNT) == 9
        m_pad = max(1, lbl_col - cm.disp_width(t["row_m"]))
        m_segs: list[tuple[str, str]] = [
            ("> " if sel_m else "  ", pal["accent"] if sel_m else ""),
            ("[m] ", pal["accent"]),
            (t["row_m"], pal["val"] if sel_m else pal["lbl"]),
            (" " * m_pad, ""),
        ]
        for idx, mk in enumerate(MODULE_KEYS):
            if idx > 0:
                m_segs.append(("  ", ""))
            if bool(mods.get(mk, True)):
                m_segs.append((g_ok, pal["ok"]))
                m_segs.append((f" {mk}", pal["val"]))
            else:
                m_segs.append((g_off, pal["alert"]))
                m_segs.append((f" {mk}", pal["dim"]))
        lines.append(_render_card_line(m_segs, w, rst=rst))

        cap_cols = norm["capsule_colors"]
        overrides = [(k, cap_cols[k]) for k in CAPSULE_MENU_KEYS if cap_cols.get(k, "auto") != "auto"]
        sel_k = (selected_mod % _MAIN_ITEM_COUNT) == 10
        k_pad = max(1, lbl_col - cm.disp_width(t["row_k"]))
        k_segs: list[tuple[str, str]] = [
            ("> " if sel_k else "  ", pal["accent"] if sel_k else ""),
            ("[k] ", pal["accent"]),
            (t["row_k"], pal["val"] if sel_k else pal["lbl"]),
            (" " * k_pad, ""),
        ]
        if overrides:
            for idx, (ck, cv) in enumerate(overrides):
                if idx > 0:
                    k_segs.append((", ", pal["dim"]))
                k_segs.append((f"{ck}=", pal["lbl"]))
                k_segs.append((cv, _tok_style(cv)))
        else:
            k_segs.append((t["all_auto"], pal["dim"]))
        lines.append(_render_card_line(k_segs, w, rst=rst))

        lines.append(_render_card_line([(t["hint_main"], pal["dim"])], w, rst=rst))

    if status_msg:
        lines.append(_render_card_line([("> ", pal["accent"]), (status_msg, pal["val"])], w, rst=rst))

    return "\n".join(lines) + "\n"


def _read_key(fd: int) -> str:
    """Read a single keypress or ANSI arrow escape sequence from a cbreak/raw tty fd."""
    ch = os.read(fd, 1)
    if not ch:
        return "\x03"
    b = ch.decode("utf-8", errors="ignore")
    if b == "\x1b":
        rlist, _, _ = select.select([fd], [], [], 0.03)
        if not rlist:
            return "\x1b"
        seq = b
        for _ in range(4):
            rlist, _, _ = select.select([fd], [], [], 0.01)
            if not rlist:
                break
            nxt = os.read(fd, 1).decode("utf-8", errors="ignore")
            if not nxt:
                break
            seq += nxt
            if nxt.isalpha() or nxt == "~":
                break
        if seq in ("\x1b[A", "\x1bOA"):
            return "UP"
        if seq in ("\x1b[B", "\x1bOB"):
            return "DOWN"
        if seq in ("\x1b[C", "\x1bOC"):
            return "RIGHT"
        if seq in ("\x1b[D", "\x1bOD"):
            return "LEFT"
        return ""
    return b


def run_setup_ui(config_path: Optional[Path] = None) -> int:
    """Run the interactive setup TUI loop. Returns 2 cleanly if stdin/stdout is not a TTY."""
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print(
            "Interactive setup requires a TTY. Use 'faiz-statusline config --help' for CLI flags.",
            file=sys.stderr,
        )
        return 2

    state = create_setup_state(load_config(config_path))
    use_color = not bool(os.environ.get("NO_COLOR"))
    fd = sys.stdin.fileno()
    old_attrs = termios.tcgetattr(fd)
    saved = False

    try:
        tty.setcbreak(fd)
        sys.stdout.write("\x1b[?1049h\x1b[?25l")
        sys.stdout.flush()
        while True:
            try:
                cols = shutil.get_terminal_size((DEFAULT_SETUP_WIDTH, 24)).columns
            except OSError:
                cols = DEFAULT_SETUP_WIDTH
            frame = render_setup_screen(
                state["cfg"],
                width=cols,
                selected_mod=state["selected_mod"],
                status_msg=state["status_msg"],
                use_color=use_color,
                mode=state["mode"],
                dirty=state["dirty"],
            )
            sys.stdout.write("\x1b[2J\x1b[H" + frame)
            sys.stdout.flush()

            try:
                key = _read_key(fd)
            except KeyboardInterrupt:
                break

            state, action = apply_setup_key(state, key)
            if action == "save":
                save_config(state["cfg"], path=config_path)
                saved = True
                break
            if action == "quit":
                break
    except KeyboardInterrupt:
        saved = False
    finally:
        try:
            sys.stdout.write("\x1b[?25h\x1b[?1049l")
            sys.stdout.flush()
        except OSError:
            pass
        termios.tcsetattr(fd, termios.TCSADRAIN, old_attrs)

    t = _ui_labels(state["cfg"])
    print(t["cli_saved"] if saved else t["cli_cancelled"])
    return 0
