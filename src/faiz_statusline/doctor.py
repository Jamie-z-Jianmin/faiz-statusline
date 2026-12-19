"""Pure StatusLine environment doctor (zero third-party deps, sandbox-safe).

Sunset When: Antigravity CLI (`agy`) natively ships statusLine diagnostics.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys
import time
from typing import Any, Callable, Mapping, Optional

from .store import sanitize_for_json

GLYPH_SAMPLE = "\ue0b6 ● \ue0b4"


def _mask_home(text: str, home: Path) -> str:
    if not text:
        return text
    return text.replace(str(home.resolve()), "~").replace(str(home), "~")


def _mask_obj(obj: Any, home: Path) -> Any:
    if isinstance(obj, str):
        return _mask_home(obj, home)
    if isinstance(obj, list):
        return [_mask_obj(x, home) for x in obj]
    if isinstance(obj, dict):
        return {k: _mask_obj(v, home) for k, v in obj.items()}
    return obj


def _age_label(path: Path, now_ts: float) -> str:
    try:
        if not path.exists():
            return "missing"
        age = max(0, int(now_ts - path.stat().st_mtime))
    except OSError:
        return "unreadable"
    if age < 60:
        return f"{age}s ago"
    if age < 3600:
        return f"{age // 60}m ago"
    return f"{age // 3600}h{(age % 3600) // 60:02d}m ago"


def run_doctor_checks(
    *,
    home: Optional[Path] = None,
    env: Optional[Mapping[str, str]] = None,
    settings_path: Optional[Path] = None,
    entry_path: Optional[Path] = None,
    managed_py_path: Optional[Path] = None,
    cache_dir: Optional[Path] = None,
    which_fn: Optional[Callable[[str], Optional[str]]] = None,
    version_info: Optional[tuple[int, int, int]] = None,
    now_epoch: Optional[float] = None,
) -> dict[str, Any]:
    active_home = home or Path.home()
    active_env = env if env is not None else os.environ
    active_settings = settings_path or (active_home / ".gemini" / "antigravity-cli" / "settings.json")
    active_entry = entry_path or (active_home / ".local" / "bin" / "faiz-statusline")
    active_py = managed_py_path or (active_home / ".local" / "share" / "faiz-statusline" / "python3")
    active_cache = cache_dir or (active_home / ".agents" / "cache")
    resolver = which_fn or shutil.which
    py_ver = version_info or (sys.version_info.major, sys.version_info.minor, sys.version_info.micro)
    now_ts = float(now_epoch) if now_epoch is not None else time.time()

    checks: list[dict[str, str]] = []

    # 1. Python >= 3.12 (0 third-party dependencies)
    py_str = f"{py_ver[0]}.{py_ver[1]}.{py_ver[2]}"
    if py_ver[:2] >= (3, 12):
        checks.append({"id": "python_runtime", "status": "pass", "title": "Python Runtime", "detail": f"Python {py_str} (0 third-party deps)"})
    else:
        checks.append({"id": "python_runtime", "status": "fail", "title": "Python Runtime", "detail": f"Python {py_str} (<3.12)", "fix": "Install Python 3.12+"})

    # 2. Managed Python symlink (anti-xcrun & anti-upgrade break)
    try:
        if os.access(active_py, os.X_OK):
            target = os.path.realpath(active_py)
            checks.append({"id": "managed_python", "status": "pass", "title": "Managed Python Link", "detail": f"{active_py} -> {target}"})
        else:
            checks.append({"id": "managed_python", "status": "warn", "title": "Managed Python Link", "detail": f"Missing or broken: {active_py}", "fix": "Run ./install.sh"})
    except OSError as exc:
        checks.append({"id": "managed_python", "status": "warn", "title": "Managed Python Link", "detail": f"Unreadable ({exc})"})

    # 3. faiz-statusline executable
    try:
        if active_entry.exists() and os.access(active_entry, os.X_OK):
            checks.append({"id": "statusline_entry", "status": "pass", "title": "StatusLine Entry", "detail": str(active_entry)})
        else:
            checks.append({"id": "statusline_entry", "status": "fail", "title": "StatusLine Entry", "detail": f"Missing or non-executable: {active_entry}", "fix": "Run ./install.sh"})
    except OSError as exc:
        checks.append({"id": "statusline_entry", "status": "warn", "title": "StatusLine Entry", "detail": f"Unreadable ({exc})"})

    # 4. Terminal TrueColor
    ct = active_env.get("COLORTERM", "")
    tm = active_env.get("TERM", "")
    tp = active_env.get("TERM_PROGRAM", "")
    tc_ok = ("truecolor" in ct or "24bit" in ct or any(k in tm for k in ("kitty", "ghostty", "direct", "256color")) or tp in ("rex", "ghostty", "iTerm.app", "WezTerm", "kitty")) and tp != "Apple_Terminal"
    checks.append({
        "id": "terminal_truecolor",
        "status": "pass" if tc_ok else "warn",
        "title": "Terminal TrueColor",
        "detail": f"COLORTERM={ct or 'unset'}, TERM_PROGRAM={tp or 'unset'}",
    })

    # 5. UTF-8 & Nerd Font sample
    loc = active_env.get("LC_ALL") or active_env.get("LC_CTYPE") or active_env.get("LANG") or ""
    utf8_ok = ("utf-8" in loc.lower()) or ("utf8" in loc.lower()) or (loc == "")
    checks.append({
        "id": "utf8_glyphs",
        "status": "pass" if utf8_ok else "warn",
        "title": "UTF-8 & Glyphs",
        "detail": f"sample: {GLYPH_SAMPLE} (locale={loc or 'default'})",
    })

    # 6. agy settings.json wiring (sandbox PermissionError safe!)
    try:
        exists = active_settings.exists()
    except OSError:
        checks.append({
            "id": "agy_settings",
            "status": "warn",
            "title": "agy settings.json",
            "detail": f"sandbox-restricted (cannot read {active_settings})",
            "fix": "Run `faiz-statusline doctor` outside sandbox to verify wiring",
        })
    else:
        if not exists:
            checks.append({"id": "agy_settings", "status": "warn", "title": "agy settings.json", "detail": f"Missing {active_settings}", "fix": "./install.sh --wire-settings"})
        else:
            try:
                raw = json.loads(active_settings.read_text(encoding="utf-8"))
                sl = raw.get("statusLine") if isinstance(raw, dict) else None
                cmd = str(sl.get("command", "")) if isinstance(sl, dict) else ""
                if isinstance(sl, dict) and sl.get("enabled") is not False and ("faiz-statusline" in cmd or cmd.endswith("statusline.sh")):
                    checks.append({"id": "agy_settings", "status": "pass", "title": "agy settings.json", "detail": f"Wired to {cmd}"})
                else:
                    checks.append({"id": "agy_settings", "status": "warn", "title": "agy settings.json", "detail": f"statusLine.command={cmd!r}", "fix": "./install.sh --wire-settings"})
            except OSError:
                checks.append({"id": "agy_settings", "status": "warn", "title": "agy settings.json", "detail": "sandbox-restricted"})
            except Exception as exc:
                checks.append({"id": "agy_settings", "status": "fail", "title": "agy settings.json", "detail": f"Invalid JSON: {exc}"})

    # 7. Usage cache & alerts.d directory
    usage_f = active_cache / "usage_snapshot.json"
    alerts_d = active_cache / "alerts.d"
    try:
        u_exists = usage_f.exists()
    except OSError:
        u_exists = False
    try:
        a_exists = alerts_d.is_dir()
    except OSError:
        a_exists = False
    checks.append({
        "id": "usage_cache",
        "status": "pass" if u_exists else "warn",
        "title": "Usage Cache & Alerts",
        "detail": f"usage: {_age_label(usage_f, now_ts)}, alerts.d: {'ready' if a_exists else 'absent (silent)'}",
    })

    # 8. agy CLI availability
    agy_bin = resolver("agy")
    checks.append({
        "id": "agy_cli",
        "status": "pass" if agy_bin else "warn",
        "title": "Antigravity CLI",
        "detail": f"agy={agy_bin or 'not on PATH'}",
    })

    summary = {k: sum(1 for c in checks if c["status"] == k) for k in ("pass", "warn", "fail", "info")}
    return {"ok": summary["fail"] == 0, "summary": summary, "glyph_sample": GLYPH_SAMPLE, "checks": checks}


def format_doctor_output(report: dict[str, Any], *, as_json: bool = False, as_markdown: bool = False, home: Optional[Path] = None) -> str:
    clean = sanitize_for_json(_mask_obj(report, home or Path.home()))
    if as_json:
        return json.dumps(clean, ensure_ascii=False, indent=2)
    s = clean["summary"]
    if as_markdown:
        lines = [
            f"## Faiz StatusLine Doctor (`{'OK' if clean['ok'] else 'FAILED'}` | pass={s['pass']} warn={s['warn']} fail={s['fail']})",
            "",
            "| Check | Status | Detail |",
            "| :--- | :---: | :--- |",
        ]
        for c in clean["checks"]:
            fix = f" (Fix: `{c['fix']}`)" if c.get("fix") else ""
            lines.append(f"| {c['title']} | `{c['status'].upper()}` | {c['detail']}{fix} |")
        return "\n".join(lines)
    out = [f"Faiz StatusLine Doctor — {'PASS' if clean['ok'] else 'FAIL'} (pass={s['pass']} warn={s['warn']} fail={s['fail']})"]
    for c in clean["checks"]:
        out.append(f"  [{c['status'].upper():4s}] {c['title']}: {c['detail']}")
        if c.get("fix"):
            out.append(f"         fix: {c['fix']}")
    return "\n".join(out)
