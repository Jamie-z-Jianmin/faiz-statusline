"""StatusLine configuration schema and atomic persistence.

Sunset When: Antigravity CLI (`agy`) natively ships full statusLine theme/layout config.
"""

from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Optional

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
    "indicator": "none",
    "secondary_metric": "burn",
    "theme": "google",
    "color_mode": "semantic",
    "quota_precision": "exact",
    "row_colors": ["blue", "blue", "blue", "blue"],
    "top_gap": False,
    "line_gap": "blank",
    "auto_wrap": True,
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
    cfg = deepcopy(DEFAULT_CONFIG)
    for key, valid in (
        ("language", VALID_LANGUAGES),
        ("style", VALID_STYLES),
        ("narrow_style", VALID_NARROW_STYLES),
        ("icons", VALID_ICONS),
        ("mobile_rows", VALID_MOBILE_ROWS),
        ("indicator", VALID_INDICATORS),
        ("secondary_metric", VALID_SECONDARY_METRICS),
        ("theme", VALID_THEMES),
        ("color_mode", VALID_COLOR_MODES),
        ("quota_precision", VALID_QUOTA_PRECISIONS),
    ):
        val = str(raw.get(key, "")).strip().lower()
        if val in valid:
            cfg[key] = val

    for bkey in ("top_gap", "auto_wrap"):
        if isinstance(raw.get(bkey), bool):
            cfg[bkey] = raw[bkey]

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
