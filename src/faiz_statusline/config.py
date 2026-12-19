"""StatusLine configuration schema and atomic persistence.

Sunset When: Antigravity CLI (`agy`) natively ships full statusLine theme/layout config.
"""

from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Any, Mapping, Optional

from . import _core_math as cm

DEFAULT_CONFIG_PATH = Path.home() / ".agents" / "statusline_config.json"

MODULE_KEYS = ("context", "cache", "speed", "quota", "sessions")
CAPSULE_COLOR_KEYS = ("context", "cache", "speed", "gemini", "claude", "gcp", "sessions", "agent")
VALID_CAPSULE_COLOR_TOKENS = ("auto", "blue", "green", "yellow", "red", "slate", "muted")
VALID_LANGUAGES = ("en", "zh")
VALID_STYLES = ("pill_flat", "pill_round", "stream", "clean", "outline", "capsule", "ghost", "powerline", "pill", "minimal")
VALID_NARROW_STYLES = ("auto", "pill_flat", "pill_round", "stream", "clean", "outline", "capsule")
VALID_ICONS = ("unicode", "nerd", "ascii")
VALID_MOBILE_ROWS = ("2", "3")
VALID_LINE_GAPS = ("none", "blank", "rule")
VALID_PRESETS = ("pills", "stream")
# Deprecated; Sunset When: v1.0.0
VALID_INDICATORS = ("ring", "bar", "none")
VALID_SECONDARY_METRICS = ("burn", "sessions")
VALID_THEMES = (
    "google",
    "gm3",
    "google_core",
    "google_tonal",
    "google_quiet",
    "nord",
    "tokyo_night",
    "catppuccin",
    "ansi",
)
VALID_COLOR_MODES = ("semantic", "row")
VALID_QUOTA_PRECISIONS = ("exact", "1dp", "int")
VALID_ROW_COLOR_TOKENS = ("blue", "green", "yellow", "red", "slate", "muted")

DEFAULT_CONFIG: dict[str, Any] = {
    "version": 3,
    "language": "en",
    "style": "pill_flat",
    "narrow_style": "auto",
    "icons": "unicode",
    "mobile_rows": "2",
    "secondary_metric": "burn",
    "theme": "google",
    "color_mode": "semantic",
    "quota_precision": "exact",
    "row_colors": ["blue", "blue", "blue", "blue"],
    "top_gap": False,
    "line_gap": "blank",
    "max_width": 0,
    "compaction_limit": 0,
    "modules": {k: True for k in MODULE_KEYS},
    "capsule_colors": {k: "auto" for k in CAPSULE_COLOR_KEYS},
}

PRESET_OVERRIDES: dict[str, dict[str, Any]] = {
    "pills": {
        "style": "pill_flat",
        "line_gap": "blank",
        "top_gap": False,
        "theme": "google",
        "color_mode": "semantic",
    },
    "stream": {
        "style": "stream",
        "line_gap": "none",
        "top_gap": False,
        "theme": "google",
        "color_mode": "semantic",
    },
}


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    tmp_path: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(path.parent),
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp:
            tmp.write(encoded)
            tmp.flush()
            os.fsync(tmp.fileno())
            tmp_path = tmp.name
        os.replace(tmp_path, str(path))
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise


def normalize_config(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize config dict; silently ignores legacy dead keys (`indicator`, `auto_wrap`)."""
    cfg = deepcopy(DEFAULT_CONFIG)
    for key, valid in (
        ("language", VALID_LANGUAGES),
        ("style", VALID_STYLES),
        ("narrow_style", VALID_NARROW_STYLES),
        ("icons", VALID_ICONS),
        ("mobile_rows", VALID_MOBILE_ROWS),
        ("secondary_metric", VALID_SECONDARY_METRICS),
        ("theme", VALID_THEMES),
        ("color_mode", VALID_COLOR_MODES),
        ("quota_precision", VALID_QUOTA_PRECISIONS),
    ):
        val = str(raw.get(key, "")).strip().lower()
        if val in valid:
            cfg[key] = val

    if isinstance(raw.get("top_gap"), bool):
        cfg["top_gap"] = raw["top_gap"]

    lg_raw = raw.get("line_gap")
    if isinstance(lg_raw, bool):
        cfg["line_gap"] = "blank" if lg_raw else "none"
    elif isinstance(lg_raw, str):
        lg_s = lg_raw.strip().lower()
        if lg_s in VALID_LINE_GAPS:
            cfg["line_gap"] = lg_s
        elif lg_s == "on":
            cfg["line_gap"] = "blank"
        elif lg_s == "off":
            cfg["line_gap"] = "none"

    for ikey in ("max_width", "compaction_limit"):
        v = raw.get(ikey)
        if isinstance(v, int) and not isinstance(v, bool) and v >= 0:
            cfg[ikey] = v

    rc = raw.get("row_colors")
    if isinstance(rc, list):
        clean_rc = [str(x).strip().lower() for x in rc if str(x).strip().lower() in VALID_ROW_COLOR_TOKENS]
        if clean_rc:
            cfg["row_colors"] = clean_rc

    mods = raw.get("modules")
    if isinstance(mods, dict):
        for k in MODULE_KEYS:
            if isinstance(mods.get(k), bool):
                cfg["modules"][k] = mods[k]

    cap_cols = raw.get("capsule_colors")
    if isinstance(cap_cols, dict):
        for k in CAPSULE_COLOR_KEYS:
            val = str(cap_cols.get(k, "")).strip().lower()
            if val in VALID_CAPSULE_COLOR_TOKENS:
                cfg["capsule_colors"][k] = val

    return cfg


def load_config(path: Optional[Path] = None) -> dict[str, Any]:
    target = path or Path(os.environ.get("FAIZ_STATUSLINE_CONFIG") or DEFAULT_CONFIG_PATH)
    if not target.exists():
        return deepcopy(DEFAULT_CONFIG)
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return deepcopy(DEFAULT_CONFIG)
    return normalize_config(raw) if isinstance(raw, dict) else deepcopy(DEFAULT_CONFIG)


def save_config(cfg: dict[str, Any], path: Optional[Path] = None) -> dict[str, Any]:
    target = path or Path(os.environ.get("FAIZ_STATUSLINE_CONFIG") or DEFAULT_CONFIG_PATH)
    normalized = normalize_config(cfg)
    atomic_write_json(target, normalized)
    return normalized


_CARD_MAX_WIDTH = 88
_CARD_MIN_WIDTH = 36

_CARD_LABELS_EN = {
    "title": "Faiz StatusLine Config",
    "sec_appearance": "Preset & Appearance",
    "sec_modules": "Modules & Color Overrides",
    "sec_layout": "Layout & Thresholds",
    "lbl_style": "Style",
    "lbl_display": "Display",
    "lbl_modules": "Modules",
    "lbl_colors": "Colors",
    "lbl_rows": "Rows",
    "lbl_layout": "Layout",
    "lbl_metrics": "Metrics",
    "lbl_limits": "Limits",
    "all_auto": "all auto",
    "auto": "auto",
    "on": "on",
    "off": "off",
}

_CARD_LABELS_ZH = {
    "title": "Faiz 状态栏配置",
    "sec_appearance": "预设与外观",
    "sec_modules": "模块与配色覆盖",
    "sec_layout": "布局与阈值",
    "lbl_style": "外观",
    "lbl_display": "显示",
    "lbl_modules": "模块",
    "lbl_colors": "胶囊色",
    "lbl_rows": "行配色",
    "lbl_layout": "布局",
    "lbl_metrics": "指标",
    "lbl_limits": "阈值",
    "all_auto": "全部自动",
    "auto": "自动",
    "on": "开",
    "off": "关",
}


def infer_preset(cfg: Mapping[str, Any]) -> str:
    """Infer built-in preset name (`pills`, `stream`, or `custom`) from config."""
    for name, overrides in PRESET_OVERRIDES.items():
        if all(cfg.get(k) == v for k, v in overrides.items()):
            return name
    return "custom"


def _resolve_card_width(width: Optional[int], env: Mapping[str, str]) -> int:
    if width is not None:
        return max(_CARD_MIN_WIDTH, min(int(width), _CARD_MAX_WIDTH))
    col_env = env.get("COLUMNS", "")
    if col_env.isdigit() and int(col_env) > 0:
        cols = int(col_env)
    else:
        try:
            cols = shutil.get_terminal_size((_CARD_MAX_WIDTH, 24)).columns
        except OSError:
            cols = _CARD_MAX_WIDTH
    return max(_CARD_MIN_WIDTH, min(cols, _CARD_MAX_WIDTH))


def _card_palette(theme_name: str, *, color: bool, env: Mapping[str, str]) -> tuple[dict[str, str], str]:
    empty = {
        "title": "",
        "section": "",
        "rule": "",
        "lbl": "",
        "val": "",
        "dim": "",
        "ok": "",
        "warn": "",
        "alert": "",
        "accent": "",
        "tok_blue": "",
        "tok_green": "",
        "tok_yellow": "",
        "tok_red": "",
        "tok_slate": "",
        "tok_muted": "",
    }
    if not color:
        return empty, ""
    from .render import RST, THEMES, _detect_truecolor

    if not _detect_truecolor(dict(env), theme_name):
        return {
            "title": "\x1b[1;36m",
            "section": "\x1b[1m",
            "rule": "\x1b[90m",
            "lbl": "\x1b[37m",
            "val": "\x1b[1;37m",
            "dim": "\x1b[90m",
            "ok": "\x1b[32m",
            "warn": "\x1b[33m",
            "alert": "\x1b[1;31m",
            "accent": "\x1b[1;36m",
            "tok_blue": "\x1b[36m",
            "tok_green": "\x1b[32m",
            "tok_yellow": "\x1b[33m",
            "tok_red": "\x1b[31m",
            "tok_slate": "\x1b[37m",
            "tok_muted": "\x1b[90m",
        }, RST

    th = THEMES.get(theme_name) or THEMES["google"]
    ic = th["icons"]
    return {
        "title": f"\x1b[1;38;2;{ic['gemini']}m",
        "section": f"\x1b[1;38;2;{th['val']}m",
        "rule": f"\x1b[38;2;{th['sep']}m",
        "lbl": f"\x1b[38;2;{th['lbl']}m",
        "val": f"\x1b[38;2;{th['val']}m",
        "dim": f"\x1b[38;2;{th['dim']}m",
        "ok": f"\x1b[38;2;{th['ok'][1]}m",
        "warn": f"\x1b[38;2;{th['warn'][1]}m",
        "alert": f"\x1b[1;38;2;{th['alert'][1]}m",
        "accent": f"\x1b[1;38;2;{ic['gemini']}m",
        "tok_blue": f"\x1b[38;2;{th['ctx'][1]}m",
        "tok_green": f"\x1b[38;2;{th['ok'][1]}m",
        "tok_yellow": f"\x1b[38;2;{th['warn'][1]}m",
        "tok_red": f"\x1b[38;2;{th['alert'][1]}m",
        "tok_slate": f"\x1b[38;2;{th['base'][1]}m",
        "tok_muted": f"\x1b[38;2;{th['muted'][1]}m",
    }, RST


def _render_card_line(segments: list[tuple[str, str]], max_w: int, *, rst: str) -> str:
    out: list[str] = []
    used = 0
    for text, style in segments:
        if not text:
            continue
        rem = max_w - used
        if rem <= 0:
            break
        tw = cm.disp_width(text)
        if tw > rem:
            text = cm.truncate_to_width(text, rem, ellipsis="..")
            tw = cm.disp_width(text)
        if not text:
            break
        if rst and style:
            out.append(f"{style}{text}{rst}")
        else:
            out.append(text)
        used += tw
    return "".join(out)


def _card_section_rule(title: str, width: int, pal: dict[str, str], *, rst: str) -> str:
    prefix = "-- "
    suffix_sep = " "
    title_max = max(8, width - 6)
    clean_title = cm.truncate_to_width(title, title_max, ellipsis="..")
    used = cm.disp_width(prefix) + cm.disp_width(clean_title) + cm.disp_width(suffix_sep)
    dashes = max(2, width - used)
    return _render_card_line(
        [(prefix, pal["rule"]), (clean_title, pal["section"]), (suffix_sep + ("-" * dashes), pal["rule"])],
        width,
        rst=rst,
    )


def _wrap_labeled_items(
    label: str,
    items: list[list[tuple[str, str]]],
    sep_seg: tuple[str, str],
    *,
    width: int,
    indent: str,
    lbl_col: int,
    pal: dict[str, str],
    rst: str,
) -> list[str]:
    pad_spaces = max(1, lbl_col - cm.disp_width(label))
    prefix_segs: list[tuple[str, str]] = [(indent, ""), (label, pal["lbl"]), (" " * pad_spaces, "")]
    prefix_w = cm.disp_width(indent) + cm.disp_width(label) + pad_spaces
    cont_indent = " " * prefix_w
    sep_w = cm.disp_width(sep_seg[0])

    if not items:
        return [_render_card_line(prefix_segs, width, rst=rst)]

    lines: list[str] = []
    cur_segs: list[tuple[str, str]] = list(prefix_segs)
    cur_w = prefix_w
    has_item_on_line = False

    for item in items:
        item_w = sum(cm.disp_width(t) for t, _ in item)
        need_w = (sep_w if has_item_on_line else 0) + item_w
        if has_item_on_line and cur_w + need_w > width:
            lines.append(_render_card_line(cur_segs, width, rst=rst))
            cur_segs = [(cont_indent, ""), *item]
            cur_w = prefix_w + item_w
            has_item_on_line = True
        else:
            if has_item_on_line:
                cur_segs.append(sep_seg)
                cur_w += sep_w
            cur_segs.extend(item)
            cur_w += item_w
            has_item_on_line = True

    lines.append(_render_card_line(cur_segs, width, rst=rst))
    return lines


def format_config_card(
    cfg: Mapping[str, Any],
    width: Optional[int] = None,
    color: Optional[bool] = None,
    *,
    env: Optional[Mapping[str, str]] = None,
) -> str:
    """Format a 3-tier readable configuration card (strictly eaw N/Na non-CJK glyphs, <= width)."""
    active_env = env if env is not None else os.environ
    norm = normalize_config(dict(cfg))
    w = _resolve_card_width(width, active_env)

    if color is None:
        if active_env.get("NO_COLOR"):
            use_color = False
        elif active_env.get("FORCE_COLOR") == "1":
            use_color = True
        else:
            use_color = sys.stdout.isatty()
    else:
        use_color = bool(color)

    lang = "zh" if norm["language"] == "zh" else "en"
    t = _CARD_LABELS_ZH if lang == "zh" else _CARD_LABELS_EN
    ascii_mode = norm["icons"] == "ascii"
    g_star = "*" if ascii_mode else "✦"
    g_ok = "+" if ascii_mode else "✓"
    g_off = "-" if ascii_mode else "✗"
    g_sep = " | " if ascii_mode else " ∙ "

    pal, rst = _card_palette(norm["theme"], color=use_color, env=active_env)
    indent = "" if w < 56 else "  "
    lbl_col = 8 if lang == "zh" else 9
    sep_seg = (g_sep, pal["dim"])
    comma_seg = (", ", pal["dim"])

    def _kv(k: str, v: str, val_style: Optional[str] = None) -> list[tuple[str, str]]:
        return [(f"{k}=", pal["dim"]), (v, pal["val"] if val_style is None else val_style)]

    def _tok_style(tok: str) -> str:
        return pal.get(f"tok_{tok}", pal["val"])

    lines: list[str] = []

    # Header line
    title_str = f"{g_star} {t['title']}"
    schema_tag = f"schema v{norm['version']}"
    gap = w - cm.disp_width(title_str) - cm.disp_width(schema_tag)
    if gap >= 2:
        lines.append(_render_card_line([(title_str, pal["title"]), (" " * gap, ""), (schema_tag, pal["dim"])], w, rst=rst))
    else:
        lines.append(_render_card_line([(title_str, pal["title"]), (g_sep, pal["dim"]), (schema_tag, pal["dim"])], w, rst=rst))

    # Tier 1: Preset & Appearance
    preset = infer_preset(norm)
    style_val = norm["style"]
    if norm["narrow_style"] != "auto":
        style_val = f"{style_val} (narrow={norm['narrow_style']})"
    lines.append(_card_section_rule(t["sec_appearance"], w, pal, rst=rst))
    lines.extend(_wrap_labeled_items(
        t["lbl_style"],
        [
            _kv("preset", preset, pal["accent"]),
            _kv("style", style_val),
            _kv("theme", norm["theme"]),
        ],
        sep_seg,
        width=w,
        indent=indent,
        lbl_col=lbl_col,
        pal=pal,
        rst=rst,
    ))
    lines.extend(_wrap_labeled_items(
        t["lbl_display"],
        [
            _kv("icons", norm["icons"]),
            _kv("color_mode", norm["color_mode"]),
            _kv("language", norm["language"]),
        ],
        sep_seg,
        width=w,
        indent=indent,
        lbl_col=lbl_col,
        pal=pal,
        rst=rst,
    ))

    # Tier 2: Modules & Color Overrides
    lines.append(_card_section_rule(t["sec_modules"], w, pal, rst=rst))
    mods = norm["modules"]
    mod_items: list[list[tuple[str, str]]] = []
    for mk in MODULE_KEYS:
        enabled = bool(mods.get(mk, True))
        if enabled:
            mod_items.append([(g_ok, pal["ok"]), (f" {mk}", pal["val"])])
        else:
            mod_items.append([(g_off, pal["alert"]), (f" {mk}", pal["dim"])])
    lines.extend(_wrap_labeled_items(
        t["lbl_modules"],
        mod_items,
        ("  ", ""),
        width=w,
        indent=indent,
        lbl_col=lbl_col,
        pal=pal,
        rst=rst,
    ))

    cap_cols = norm["capsule_colors"]
    overrides = [(k, cap_cols[k]) for k in CAPSULE_COLOR_KEYS if cap_cols.get(k, "auto") != "auto"]
    if overrides:
        color_items = [[(f"{k}=", pal["lbl"]), (v, _tok_style(v))] for k, v in overrides]
    else:
        color_items = [[(t["all_auto"], pal["dim"])]]
    lines.extend(_wrap_labeled_items(
        t["lbl_colors"],
        color_items,
        comma_seg,
        width=w,
        indent=indent,
        lbl_col=lbl_col,
        pal=pal,
        rst=rst,
    ))

    row_items = [[(tok, _tok_style(tok))] for tok in norm["row_colors"]]
    lines.extend(_wrap_labeled_items(
        t["lbl_rows"],
        row_items,
        comma_seg,
        width=w,
        indent=indent,
        lbl_col=lbl_col,
        pal=pal,
        rst=rst,
    ))

    # Tier 3: Layout & Thresholds
    lines.append(_card_section_rule(t["sec_layout"], w, pal, rst=rst))
    top_str = t["on"] if norm["top_gap"] else t["off"]
    lines.extend(_wrap_labeled_items(
        t["lbl_layout"],
        [
            _kv("line_gap", norm["line_gap"]),
            _kv("top_gap", top_str),
            _kv("mobile_rows", norm["mobile_rows"]),
        ],
        sep_seg,
        width=w,
        indent=indent,
        lbl_col=lbl_col,
        pal=pal,
        rst=rst,
    ))
    lines.extend(_wrap_labeled_items(
        t["lbl_metrics"],
        [
            _kv("quota_precision", norm["quota_precision"]),
            _kv("secondary_metric", norm["secondary_metric"]),
        ],
        sep_seg,
        width=w,
        indent=indent,
        lbl_col=lbl_col,
        pal=pal,
        rst=rst,
    ))
    comp_val = str(norm["compaction_limit"]) if norm["compaction_limit"] > 0 else f"0 ({t['auto']})"
    maxw_val = str(norm["max_width"]) if norm["max_width"] > 0 else f"0 ({t['auto']})"
    lines.extend(_wrap_labeled_items(
        t["lbl_limits"],
        [
            _kv("compaction_limit", comp_val),
            _kv("max_width", maxw_val),
        ],
        sep_seg,
        width=w,
        indent=indent,
        lbl_col=lbl_col,
        pal=pal,
        rst=rst,
    ))

    if lang == "zh":
        tip_prefix = "提示: "
        tip_body = f"faiz-statusline setup (交互配置){g_sep}--lang en{g_sep}--preset pills|stream"
    else:
        tip_prefix = "Tip: "
        tip_body = f"faiz-statusline setup (interactive){g_sep}--lang zh{g_sep}--preset pills|stream"
    lines.append(_render_card_line([(tip_prefix, pal["accent"]), (tip_body, pal["dim"])], w, rst=rst))

    return "\n".join(lines) + "\n"
