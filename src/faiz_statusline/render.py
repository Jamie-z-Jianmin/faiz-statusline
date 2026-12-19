"""A-Strict (<60ms) Split-Rail Micro-Pills StatusLine renderer for Antigravity CLI (agy).

Sunset When: Antigravity CLI (`agy`) natively renders split-rail micro-pills, inline quota
pace/ETA, effective auto-compact context ceiling, and isolated GCP ADC 60s rate telemetry.

IMPORT FIREWALL: Only stdlib whitelist (sys, os, time, select, json, unicodedata, errno)
plus `_core_math` may be imported on the render hot path.
"""

from __future__ import annotations

import errno
import json
import os
import select
import sys
import time

from . import _core_math as cm

RST = "\x1b[0m"
TRANSCRIPT_TAIL_BYTES = 32768
ALERTS_MAX_FILES = 32
ALERTS_MAX_BYTES = 4096

# 3-Tier Semantic Icon Packs (unicode pack strictly uses eaw=N 1-cell glyphs)
ICON_PACKS = {
    "unicode": {
        "context": "◫",
        "cache": "⧉",
        "speed": "»",
        "gemini": "✦",
        "claude": "✻",
        "sessions": "⛁",
        "gcp": "☁",
        "gcp_burn": "⛁",
        "agent": "⚑",
        "orch": "❖",
    },
    "nerd": {
        "context": "󰍛",
        "cache": "󱐋",
        "speed": "󰓅",
        "gemini": "✦",
        "claude": "✻",
        "sessions": "󰈸",
        "gcp": "󰅟",
        "gcp_burn": "󰈸",
        "agent": "󰀦",
        "orch": "󱂬",
    },
    "ascii": {
        "context": "W",
        "cache": "~",
        "speed": ">",
        "gemini": "G",
        "claude": "C",
        "sessions": "#",
        "gcp": "@",
        "gcp_burn": "#",
        "agent": "!",
        "orch": "*",
    },
}

# Google Official Dark Palettes + Classic Presets
# Each slot tuple: (bg_rgb, accent_fg_rgb, val_fg_rgb, brd_rgb, ansi16)
THEMES = {
    "google": {
        "lbl": "154;160;166",
        "dim": "116;119;117",
        "val": "227;227;227",
        "sep": "68;71;78",
        "icons": {
            "context": "168;199;250",
            "cache": "109;213;140",
            "speed": "197;138;249",
            "gemini": "168;199;250",
            "claude": "252;173;112",
            "sessions": "196;199;197",
            "gcp": "120;217;236",
            "gcp_burn": "196;199;197",
            "agent": "242;139;130",
            "orch": "168;199;250",
        },
        "base": ("37;39;42", "196;199;197", "227;227;227", "84;92;108", ""),
        "ctx": ("31;39;51", "168;199;250", "227;227;227", "84;108;150", "\x1b[36m"),
        "gem_active": ("27;43;68", "168;199;250", "227;227;227", "84;118;172", "\x1b[36m"),
        "cla_active": ("51;36;26", "252;173;112", "227;227;227", "158;108;74", "\x1b[33m"),
        "ok": ("25;43;33", "109;213;140", "227;227;227", "72;132;96", "\x1b[32m"),
        "warn": ("51;42;20", "253;214;99", "253;214;99", "166;138;64", "\x1b[33m"),
        "alert": ("60;31;30", "242;139;130", "242;139;130", "174;84;82", "\x1b[31m"),
        "gcp": ("24;44;52", "120;217;236", "227;227;227", "72;134;152", "\x1b[36m"),
        "idle": ("37;39;42", "154;160;166", "154;160;166", "78;82;90", "\x1b[90m"),
        "muted": ("34;36;40", "116;119;117", "116;119;117", "70;74;82", "\x1b[90m"),
    },
    "google_core": {
        "lbl": "154;160;166",
        "dim": "112;117;122",
        "val": "232;234;237",
        "sep": "68;71;78",
        "icons": {
            "context": "138;180;248",
            "cache": "129;201;149",
            "speed": "138;180;248",
            "gemini": "138;180;248",
            "claude": "253;214;99",
            "sessions": "154;160;166",
            "gcp": "138;180;248",
            "gcp_burn": "154;160;166",
            "agent": "242;139;130",
            "orch": "138;180;248",
        },
        "base": ("40;41;44", "154;160;166", "232;234;237", "84;92;108", ""),
        "ctx": ("32;40;54", "138;180;248", "232;234;237", "84;108;150", "\x1b[36m"),
        "gem_active": ("26;49;82", "138;180;248", "232;234;237", "84;118;172", "\x1b[36m"),
        "cla_active": ("51;43;24", "253;214;99", "232;234;237", "166;138;64", "\x1b[33m"),
        "ok": ("24;46;33", "129;201;149", "232;234;237", "72;132;96", "\x1b[32m"),
        "warn": ("54;44;20", "253;214;99", "253;214;99", "166;138;64", "\x1b[33m"),
        "alert": ("61;32;31", "242;139;130", "242;139;130", "174;84;82", "\x1b[31m"),
        "gcp": ("26;49;82", "138;180;248", "232;234;237", "84;118;172", "\x1b[36m"),
        "idle": ("40;41;44", "154;160;166", "154;160;166", "78;82;90", "\x1b[90m"),
        "muted": ("36;37;40", "112;117;122", "112;117;122", "70;74;82", "\x1b[90m"),
    },
    "google_tonal": {
        "lbl": "176;182;190",
        "dim": "134;140;148",
        "val": "241;243;244",
        "sep": "76;80;88",
        "icons": {
            "context": "211;227;253",
            "cache": "196;238;208",
            "speed": "232;222;248",
            "gemini": "211;227;253",
            "claude": "255;221;194",
            "sessions": "227;227;227",
            "gcp": "194;231;255",
            "gcp_burn": "227;227;227",
            "agent": "249;222;220",
            "orch": "211;227;253",
        },
        "base": ("43;45;48", "227;227;227", "241;243;244", "96;102;112", ""),
        "ctx": ("24;52;94", "211;227;253", "241;243;244", "84;118;172", "\x1b[36m"),
        "gem_active": ("18;60;120", "211;227;253", "241;243;244", "94;138;202", "\x1b[36m"),
        "cla_active": ("71;43;25", "255;221;194", "241;243;244", "178;120;82", "\x1b[33m"),
        "ok": ("18;59;34", "196;238;208", "241;243;244", "82;152;110", "\x1b[32m"),
        "warn": ("71;53;10", "254;239;195", "254;239;195", "184;150;66", "\x1b[33m"),
        "alert": ("96;26;23", "249;222;220", "249;222;220", "196;94;92", "\x1b[31m"),
        "gcp": ("18;60;84", "194;231;255", "241;243;244", "84;148;178", "\x1b[36m"),
        "idle": ("43;45;48", "176;182;190", "176;182;190", "86;90;98", "\x1b[90m"),
        "muted": ("38;40;44", "134;140;148", "134;140;148", "74;78;86", "\x1b[90m"),
    },
    "google_quiet": {
        "lbl": "142;148;156",
        "dim": "104;109;117",
        "val": "232;234;237",
        "sep": "62;66;74",
        "icons": {
            "context": "138;180;248",
            "cache": "154;160;166",
            "speed": "154;160;166",
            "gemini": "138;180;248",
            "claude": "154;160;166",
            "sessions": "154;160;166",
            "gcp": "138;180;248",
            "gcp_burn": "154;160;166",
            "agent": "242;139;130",
            "orch": "138;180;248",
        },
        "base": ("36;38;41", "154;160;166", "232;234;237", "78;84;96", ""),
        "ctx": ("36;38;41", "138;180;248", "232;234;237", "78;84;96", "\x1b[36m"),
        "gem_active": ("26;45;71", "138;180;248", "232;234;237", "84;118;172", "\x1b[36m"),
        "cla_active": ("26;45;71", "138;180;248", "232;234;237", "84;118;172", "\x1b[36m"),
        "ok": ("36;38;41", "154;160;166", "232;234;237", "78;84;96", "\x1b[32m"),
        "warn": ("51;42;20", "253;214;99", "253;214;99", "166;138;64", "\x1b[33m"),
        "alert": ("60;31;30", "242;139;130", "242;139;130", "174;84;82", "\x1b[31m"),
        "gcp": ("26;45;71", "138;180;248", "232;234;237", "84;118;172", "\x1b[36m"),
        "idle": ("36;38;41", "142;148;156", "142;148;156", "72;76;84", "\x1b[90m"),
        "muted": ("32;34;38", "104;109;117", "104;109;117", "66;70;78", "\x1b[90m"),
    },
    "nord": {
        "lbl": "139;152;176",
        "dim": "104;116;138",
        "val": "236;239;244",
        "sep": "67;76;94",
        "icons": {
            "context": "136;192;208",
            "cache": "163;190;140",
            "speed": "180;142;173",
            "gemini": "129;161;193",
            "claude": "208;135;112",
            "sessions": "235;203;139",
            "gcp": "143;188;187",
            "gcp_burn": "235;203;139",
            "agent": "191;97;106",
            "orch": "136;192;208",
        },
        "base": ("36;41;51", "136;192;208", "236;239;244", "76;86;106", ""),
        "ctx": ("36;51;68", "136;192;208", "236;239;244", "94;129;172", "\x1b[36m"),
        "gem_active": ("36;51;71", "129;161;193", "236;239;244", "94;129;172", "\x1b[36m"),
        "cla_active": ("54;40;36", "208;135;112", "236;239;244", "168;112;96", "\x1b[33m"),
        "ok": ("35;51;42", "163;190;140", "236;239;244", "116;148;104", "\x1b[32m"),
        "warn": ("56;49;36", "235;203;139", "235;203;139", "168;144;94", "\x1b[33m"),
        "alert": ("59;36;41", "191;97;106", "191;97;106", "162;82;90", "\x1b[31m"),
        "gcp": ("34;53;57", "143;188;187", "236;239;244", "94;142;140", "\x1b[36m"),
        "idle": ("36;41;51", "139;152;176", "139;152;176", "72;82;100", "\x1b[90m"),
        "muted": ("34;38;48", "104;116;138", "104;116;138", "68;76;92", "\x1b[90m"),
    },
    "tokyo_night": {
        "lbl": "136;148;186",
        "dim": "102;112;148",
        "val": "205;214;248",
        "sep": "62;68;94",
        "icons": {
            "context": "125;207;255",
            "cache": "158;206;106",
            "speed": "187;154;247",
            "gemini": "122;162;247",
            "claude": "255;158;100",
            "sessions": "224;175;104",
            "gcp": "125;207;255",
            "gcp_burn": "224;175;104",
            "agent": "247;118;142",
            "orch": "122;162;247",
        },
        "base": ("36;40;59", "122;162;247", "205;214;248", "78;86;122", ""),
        "ctx": ("34;52;80", "125;207;255", "205;214;248", "84;118;172", "\x1b[36m"),
        "gem_active": ("34;52;88", "122;162;247", "205;214;248", "92;124;196", "\x1b[36m"),
        "cla_active": ("60;42;34", "255;158;100", "205;214;248", "178;116;82", "\x1b[33m"),
        "ok": ("34;56;46", "158;206;106", "205;214;248", "96;148;84", "\x1b[32m"),
        "warn": ("64;52;30", "224;175;104", "224;175;104", "168;134;78", "\x1b[33m"),
        "alert": ("72;34;46", "247;118;142", "247;118;142", "184;82;104", "\x1b[31m"),
        "gcp": ("34;56;74", "125;207;255", "205;214;248", "84;142;172", "\x1b[36m"),
        "idle": ("36;40;59", "136;148;186", "136;148;186", "70;78;108", "\x1b[90m"),
        "muted": ("32;36;54", "102;112;148", "102;112;148", "64;72;98", "\x1b[90m"),
    },
    "catppuccin": {
        "lbl": "166;173;200",
        "dim": "127;132;156",
        "val": "205;214;244",
        "sep": "69;71;90",
        "icons": {
            "context": "137;220;235",
            "cache": "166;227;161",
            "speed": "203;166;247",
            "gemini": "137;180;250",
            "claude": "250;179;135",
            "sessions": "249;226;175",
            "gcp": "137;220;235",
            "gcp_burn": "249;226;175",
            "agent": "243;139;168",
            "orch": "137;180;250",
        },
        "base": ("44;46;62", "137;180;250", "205;214;244", "88;91;112", ""),
        "ctx": ("38;58;74", "137;220;235", "205;214;244", "94;142;164", "\x1b[36m"),
        "gem_active": ("38;54;86", "137;180;250", "205;214;244", "96;132;192", "\x1b[36m"),
        "cla_active": ("66;48;40", "250;179;135", "205;214;244", "178;126;98", "\x1b[33m"),
        "ok": ("38;64;48", "166;227;161", "205;214;244", "104;156;112", "\x1b[32m"),
        "warn": ("70;58;36", "249;226;175", "249;226;175", "176;150;102", "\x1b[33m"),
        "alert": ("74;36;48", "243;139;168", "243;139;168", "184;94;118", "\x1b[31m"),
        "gcp": ("38;58;74", "137;220;235", "205;214;244", "94;142;164", "\x1b[36m"),
        "idle": ("44;46;62", "166;173;200", "166;173;200", "80;84;104", "\x1b[90m"),
        "muted": ("40;42;56", "127;132;156", "127;132;156", "74;78;96", "\x1b[90m"),
    },
}
THEMES["gm3"] = THEMES["google"]

ROW_TOKEN_TO_SLOT = {
    "blue": "ctx",
    "green": "ok",
    "yellow": "warn",
    "red": "alert",
    "slate": "base",
    "muted": "muted",
}

LANG_EN = {
    "context": "Context ", "ctx": "Ctx ", "cache": "Cache ",
    "speed": "Speed ", "session": "Session ", "sess": "Sess ",
    "sync": "Quota syncing", "cold": "cold!", "full": "Full",
    "approval": "APPROVAL REQUIRED", "error": "AGENT ERROR",
    "out": "out", "hit": "hit",
}
LANG_ZH = {
    "context": "上下文 ", "ctx": "上文 ", "cache": "缓存 ",
    "speed": "速率 ", "session": "本话 ", "sess": "会话 ",
    "sync": "配额同步中", "cold": "冷却!", "full": "满额",
    "approval": "待审批确认", "error": "代理异常",
    "out": "出", "hit": "命中",
}

# Step-down tie-breaker priority: higher trims first when a row overflows
TRIM_PRIORITY = {
    "claude_idle": 90,
    "gemini_idle": 88,
    "sessions": 70,
    "gcp_burn": 68,
    "cache": 60,
    "speed": 55,
    "orch": 50,
    "context": 40,
    "gemini": 30,
    "claude": 30,
    "gcp": 30,
    "cache_alert": 25,
}


def _safe_json_file(path: str, max_bytes: int = 262_144) -> dict:
    if not path:
        return {}
    try:
        st = os.stat(path)
        if st.st_size <= 0 or st.st_size > max_bytes:
            return {}
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            obj = json.load(fh)
        return obj if isinstance(obj, dict) else {}
    except (OSError, ValueError):
        return {}


def _file_mtime(path: str) -> int:
    try:
        return int(os.stat(path).st_mtime)
    except OSError:
        return 0


def read_stdin_fast(timeout_s: float = 1.0, fd: int | None = None) -> dict:
    """Read JSON payload from stdin with 1s timeout & immediate complete-JSON early exit (#698)."""
    if fd is None:
        try:
            fd = sys.stdin.fileno()
        except (OSError, ValueError):
            return {}
    try:
        if os.isatty(fd):
            return {}
    except OSError:
        return {}

    chunks = []
    deadline = time.monotonic() + timeout_s
    while True:
        rem = deadline - time.monotonic()
        if rem <= 0:
            break
        try:
            rlist, _, _ = select.select([fd], [], [], rem)
        except (OSError, ValueError):
            break
        if not rlist:
            break
        try:
            chunk = os.read(fd, 65536)
        except OSError as exc:
            if exc.errno in (errno.EAGAIN, errno.EINTR):
                continue
            break
        if not chunk:
            break
        chunks.append(chunk)
        raw = (chunks[0] if len(chunks) == 1 else b"".join(chunks)).decode("utf-8", errors="replace")
        s = raw.lstrip("\ufeff").strip()
        if s.startswith("{") and s.endswith("}"):
            try:
                obj = json.loads(s)
                if isinstance(obj, dict):
                    return obj
            except ValueError:
                pass

    if not chunks:
        return {}
    raw = (chunks[0] if len(chunks) == 1 else b"".join(chunks)).decode("utf-8", errors="replace")
    s = raw.lstrip("\ufeff").strip()
    if not s:
        return {}
    try:
        obj = json.loads(s)
        return obj if isinstance(obj, dict) else {}
    except ValueError:
        return {}


def spawn_detached_refresh(entry_bin: str, extra_args: list[str]) -> bool:
    """Pure-os POSIX double-fork detached background refresh (zero subprocess import, zero FD leak)."""
    if not entry_bin or not os.access(entry_bin, os.X_OK):
        return False
    try:
        pid = os.fork()
    except OSError:
        return False
    if pid > 0:
        try:
            os.waitpid(pid, 0)
        except OSError:
            pass
        return True
    try:
        os.setsid()
        pid2 = os.fork()
        if pid2 > 0:
            os._exit(0)
        devnull = os.open(os.devnull, os.O_RDWR)
        os.dup2(devnull, 0)
        os.dup2(devnull, 1)
        os.dup2(devnull, 2)
        if devnull > 2:
            os.close(devnull)
        os.closerange(3, 512)
        env = dict(os.environ)
        env["FAIZ_STATUSLINE_SILENT"] = "1"
        env["FAIZ_NO_DASH"] = "1"
        os.execve(entry_bin, [entry_bin, *extra_args], env)
    except BaseException:
        os._exit(1)
    return False


def _detect_truecolor(env: dict[str, str], theme: str) -> bool:
    if theme == "ansi" or env.get("NO_COLOR"):
        return False
    ct = env.get("COLORTERM", "")
    if "truecolor" in ct or "24bit" in ct:
        return True
    tm = env.get("TERM", "")
    if "kitty" in tm or "ghostty" in tm or "direct" in tm:
        return True
    tp = env.get("TERM_PROGRAM", "")
    if tp in ("rex", "ghostty", "iTerm.app", "WezTerm", "kitty"):
        return True
    if tp == "Apple_Terminal":
        return False
    if "256color" in tm:
        return True
    return False


def _resolve_term_width(payload: dict, cfg: dict, env: dict[str, str]) -> int:
    max_w = cfg.get("max_width")
    if isinstance(max_w, int) and not isinstance(max_w, bool) and max_w > 0:
        return max_w
    for cand in (env.get("FAIZ_TERM_WIDTH"), payload.get("terminal_width"), env.get("COLUMNS")):
        if isinstance(cand, int) and not isinstance(cand, bool) and cand > 0:
            return cand
        if isinstance(cand, str) and cand.isdigit() and int(cand) > 0:
            return int(cand)
    return 100


def _resolve_transcript_path(payload: dict, env: dict[str, str], home: str) -> str:
    """Strict transcript resolution from explicit env/stdin ONLY (never scans global brain dir)."""
    if "FAIZ_TRANSCRIPT_PATH" in env:
        tp = env.get("FAIZ_TRANSCRIPT_PATH", "").strip()
        return tp if (tp and os.path.isfile(tp)) else ""
    t_in = payload.get("transcript_path")
    if isinstance(t_in, str) and t_in.strip():
        if os.path.isfile(t_in):
            return t_in
        t_fix = t_in.replace("/.gemini/antigravity/", "/.gemini/antigravity-cli/")
        if t_fix != t_in and os.path.isfile(t_fix):
            return t_fix
    cid = payload.get("conversation_id") or payload.get("session_id")
    if isinstance(cid, str) and cid and "/" not in cid and ".." not in cid:
        cand = os.path.join(home, ".gemini", "antigravity-cli", "brain", cid, ".system_generated", "logs", "transcript.jsonl")
        if os.path.isfile(cand):
            return cand
    return ""


def _read_transcript_tail(
    t_path: str,
    now_ts: int,
    *,
    is_gcp_mode: bool,
    cache_dir: str,
) -> tuple[float | None, int | None, int | None, int | None, int | None]:
    """Read strictly the last 32KB of transcript_path for cache hit, age, live tok/s, cache_read, and last_out."""
    if not t_path:
        return (None, None, None, None, None)
    try:
        st = os.stat(t_path)
        size = st.st_size
        t_mtime = int(st.st_mtime)
        if size <= 0:
            return (None, None, None, None, None)
        with open(t_path, "rb") as fh:
            if size > TRANSCRIPT_TAIL_BYTES:
                fh.seek(size - TRANSCRIPT_TAIL_BYTES)
                raw = fh.read()
                nl = raw.find(b"\n")
                if nl != -1:
                    raw = raw[nl + 1 :]
            else:
                raw = fh.read()
    except OSError:
        return (None, None, None, None, None)

    steps = []
    for bline in raw.splitlines():
        if not bline:
            continue
        try:
            obj = json.loads(bline)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        steps.append({
            "idx": obj.get("step_index"),
            "type": obj.get("type", ""),
            "status": obj.get("status", ""),
            "ts": cm.parse_iso_epoch(obj.get("created_at")),
            "inp": int(obj.get("input_tokens") or 0),
            "cr": int(obj.get("cache_read_tokens") or 0),
            "out": int(obj.get("output_tokens") or 0),
        })

    cache_hit = None
    cache_age = None
    cache_read_tok = None
    for s in reversed(steps):
        if s["type"] == "PLANNER_RESPONSE" and (s["inp"] + s["cr"]) > 0:
            cache_hit = (s["cr"] / (s["inp"] + s["cr"])) * 100.0
            cache_read_tok = s["cr"] if s["cr"] > 0 else None
            if s["ts"] is not None:
                cache_age = max(0, now_ts - s["ts"])
            break

    live_tps = None
    last_out_tok = None
    n_steps = len(steps)
    for i in range(n_steps - 1, -1, -1):
        s = steps[i]
        if s["type"] == "PLANNER_RESPONSE" and s["status"] == "DONE" and s["out"] > 0 and s["ts"] is not None:
            dt = None
            if i + 1 < n_steps:
                nxt = steps[i + 1]
                if nxt["type"] != "USER_INPUT" and nxt["ts"] is not None:
                    dt = nxt["ts"] - s["ts"]
            else:
                dt = t_mtime - s["ts"]
            if dt is not None and 1 <= dt <= 300:
                live_tps = int(round(s["out"] / dt))
                last_out_tok = s["out"]
                break

    # Best-effort update of gcp_win/<cid>.tsv when in GCP mode (silently ignored in read-only sandbox)
    if is_gcp_mode and t_mtime >= now_ts - 90 and "/brain/" in t_path:
        try:
            cid = t_path.split("/brain/", 1)[1].split("/", 1)[0]
            if cid and ".." not in cid:
                win_dir = os.path.join(cache_dir, "gcp_win")
                tsv_path = os.path.join(win_dir, f"{cid}.tsv")
                hdr = ""
                if os.path.isfile(tsv_path):
                    with open(tsv_path, "r", encoding="utf-8", errors="ignore") as fh:
                        hdr = fh.readline().strip()
                if hdr != f"# sz={size}":
                    cut = now_ts - 90
                    dedup = {}
                    rows = []
                    for s in steps:
                        if s["type"] == "PLANNER_RESPONSE" and s["ts"] is not None and s["ts"] >= cut:
                            tot = s["inp"] + s["cr"] + s["out"]
                            row = f"{'' if s['idx'] is None else s['idx']}\t{s['ts']}\t{tot}"
                            if s["idx"] is not None:
                                dedup[s["idx"]] = row
                            else:
                                rows.append(row)
                    all_rows = list(dedup.values()) + rows
                    os.makedirs(win_dir, exist_ok=True)
                    tmp_p = f"{tsv_path}.tmp.{os.getpid()}"
                    with open(tmp_p, "w", encoding="utf-8") as fh:
                        fh.write(f"# sz={size}\n")
                        for r in all_rows:
                            fh.write(r + "\n")
                    os.replace(tmp_p, tsv_path)
        except OSError:
            pass

    return (cache_hit, cache_age, live_tps, cache_read_tok, last_out_tok)


def read_alerts_dir(alerts_dir: str, now_ts: int) -> list[dict]:
    """100% read-only alerts.d/*.json reader + optional _watchdog.json dead-man's switch."""
    if not alerts_dir or not os.path.isdir(alerts_dir):
        return []
    alerts = []
    try:
        entries = list(os.scandir(alerts_dir))
    except OSError:
        return []

    wd_path = os.path.join(alerts_dir, "_watchdog.json")
    if os.path.isfile(wd_path):
        wd = _safe_json_file(wd_path, max_bytes=ALERTS_MAX_BYTES)
        exp_by = wd.get("expect_by")
        if isinstance(exp_by, (int, float)) and not isinstance(exp_by, bool) and now_ts > int(exp_by):
            lbl = str(wd.get("label") or "OPS")[:12].strip()
            alerts.append({"level": "alert", "msg": f"! {lbl} WATCHDOG STALE", "priority": 0})

    scanned = 0
    for ent in entries:
        if scanned >= ALERTS_MAX_FILES:
            break
        name = ent.name
        if name.startswith(".") or name.startswith("_") or name.endswith(".tmp") or not name.endswith(".json"):
            continue
        scanned += 1
        data = _safe_json_file(ent.path, max_bytes=ALERTS_MAX_BYTES)
        if not data:
            continue
        exp = data.get("expires_at")
        if not isinstance(exp, (int, float)) or isinstance(exp, bool) or int(exp) <= now_ts:
            continue
        msg = str(data.get("msg") or "").replace("\n", " ").replace("\r", " ").strip()
        if not msg:
            continue
        lvl = str(data.get("level") or "warn").lower()
        if lvl not in ("alert", "warn", "info"):
            lvl = "warn"
        prio = 1 if lvl == "alert" else (2 if lvl == "warn" else 3)
        alerts.append({"level": lvl, "msg": cm.truncate_to_width(msg, 32), "priority": prio})

    alerts.sort(key=lambda a: (a["priority"], a["msg"]))
    return alerts


def _maybe_trigger_bg_refresh(
    *,
    env: dict[str, str],
    cache_dir: str,
    usage_cache: str,
    has_stdin_quota: bool,
    is_gcp_mode: bool,
    now_ts: int,
    entry_bin: str,
) -> None:
    if env.get("FAIZ_STATUSLINE_NO_BG") == "1" or not entry_bin:
        return
    u_mt = _file_mtime(usage_cache)
    u_age = (now_ts - u_mt) if u_mt > 0 else 999999
    stamp = os.path.join(cache_dir, ".bg_local_ts" if is_gcp_mode else ".bg_usage_ts")
    s_mt = _file_mtime(stamp)
    s_age = (now_ts - s_mt) if s_mt > 0 else 999999

    if is_gcp_mode:
        cooldown = 45
        need = (u_mt == 0) or (u_age > cooldown and s_age > cooldown)
        args = ["--once-json", "--local-only"]
    elif has_stdin_quota:
        cooldown = 600
        need = s_age > cooldown
        args = ["--once-json"]
    else:
        cooldown = 60
        need = (u_mt == 0) or (s_age > cooldown)
        args = ["--once-json"]

    if not need:
        return
    lock_d = os.path.join(cache_dir, "bg_refresh.lock.d")
    try:
        os.makedirs(cache_dir, exist_ok=True)
        if os.path.isdir(lock_d) and (now_ts - _file_mtime(lock_d)) > 45:
            try:
                os.rmdir(lock_d)
            except OSError:
                pass
        os.mkdir(lock_d)
        try:
            with open(stamp, "w", encoding="utf-8") as fh:
                fh.write(str(now_ts))
        except OSError:
            pass
        spawn_detached_refresh(entry_bin, [*args, "--unlock-dir", lock_d])
    except OSError:
        return


def _cap_chrome(style: str) -> int:
    if style in ("minimal", "clean", "stream"):
        return 0
    if style in ("pill_flat", "pill_round", "ghost"):
        return 2
    if style == "pill":
        return 3
    return 4


def _parts_plain(icon: str, parts: list[tuple[str, str]]) -> str:
    body = "".join(p[0] for p in parts)
    return f"{icon} {body}" if icon else body


def _tier_width(icon: str, parts: list[tuple[str, str]], style: str) -> int:
    return cm.disp_width(_parts_plain(icon, parts)) + _cap_chrome(style)


def _clamp_parts(icon: str, parts: list[tuple[str, str]], budget: int, style: str) -> list[tuple[str, str]]:
    chrome = _cap_chrome(style)
    ipx = (cm.disp_width(icon) + 1) if icon else 0
    txt_max = budget - chrome - ipx
    if txt_max <= 1:
        return [("…", "val")]
    cur_w = sum(cm.disp_width(p[0]) for p in parts)
    if cur_w <= txt_max:
        return parts
    rem = txt_max
    out = []
    for txt, role in parts:
        if rem <= 0:
            break
        w = cm.disp_width(txt)
        if w <= rem:
            out.append((txt, role))
            rem -= w
        else:
            out.append((cm.truncate_to_width(txt, rem), role))
            rem = 0
    return out


def _dedup_tiers(icon: str, raw_tiers: list[list[tuple[str, str]]], style: str) -> list[list[tuple[str, str]]]:
    """Keep strictly shrinking unique tiers (widest first)."""
    out = []
    seen = set()
    for t in raw_tiers:
        key = "".join(p[0] for p in t)
        if key in seen:
            continue
        seen.add(key)
        out.append(t)
    # Sort descending by rendered width while keeping original order for ties
    out.sort(key=lambda t: _tier_width(icon, t, style), reverse=True)
    return out


def _build_tiered_capsules(
    payload: dict,
    usage: dict,
    cfg: dict,
    env: dict[str, str],
    *,
    now_ts: int,
    eff_cols: int,
    is_gcp_mode: bool,
    cache_dir: str,
    t_path: str,
    has_tc: bool,
    style: str,
) -> tuple[dict[str, dict], list[dict]]:
    """Build per-capsule multi-tier specs (T4 -> T0) + pure-stdin high-priority alerts."""
    L = LANG_ZH if cfg.get("language") == "zh" else LANG_EN
    icon_pack_name = str(cfg.get("icons") or "unicode").lower()
    if not has_tc and icon_pack_name == "nerd":
        icon_pack_name = "unicode"
    IC = ICON_PACKS.get(icon_pack_name, ICON_PACKS["unicode"])
    q_prec = str(cfg.get("quota_precision") or "exact")
    sec_metric = str(cfg.get("secondary_metric") or "burn")
    mods = cfg.get("modules") if isinstance(cfg.get("modules"), dict) else {}
    m_ctx = mods.get("context", True) is not False
    m_cache = mods.get("cache", True) is not False
    m_speed = mods.get("speed", True) is not False
    m_quota = mods.get("quota", True) is not False
    m_sess = mods.get("sessions", True) is not False

    model_obj = payload.get("model") if isinstance(payload.get("model"), dict) else {}
    active_family = cm.resolve_quota_family(model_obj)
    cw_obj = payload.get("context_window") if isinstance(payload.get("context_window"), dict) else {}
    user_comp_lim = cfg.get("compaction_limit")
    ctx_info = cm.resolve_effective_context(
        cw_obj,
        model_obj,
        exceeds_200k=bool(payload.get("exceeds_200k_tokens")),
        compaction_limit=user_comp_lim if isinstance(user_comp_lim, int) else 0,
    )

    cache_hit, cache_age, live_tps, cache_read_tok, last_out_tok = _read_transcript_tail(
        t_path, now_ts, is_gcp_mode=is_gcp_mode, cache_dir=cache_dir
    )
    if cache_hit is None:
        cur_u = cw_obj.get("current_usage")
        if isinstance(cur_u, dict):
            cr_in = int(cur_u.get("cache_read_input_tokens") or 0)
            den = int(cur_u.get("input_tokens") or 0) + cr_in + int(cur_u.get("cache_creation_input_tokens") or 0)
            if den > 0:
                cache_hit = (cr_in / den) * 100.0
                if cr_in > 0:
                    cache_read_tok = cr_in

    caps: dict[str, dict] = {}
    stdin_alerts: list[dict] = []

    def _reg(cap_id: str, icon: str, tiers: list[list[tuple[str, str]]], slot: str, *, bold_val: bool = False, trim_key: str | None = None) -> None:
        caps[cap_id] = {
            "cap_id": cap_id,
            "icon": icon,
            "tiers": _dedup_tiers(icon, tiers, style),
            "slot": slot,
            "bold_val": bold_val,
            "trim_key": trim_key or cap_id,
        }

    # 1. Context (Clean effective percentage + !200k only; no progress bar or redundant token ratio)
    if m_ctx:
        cp = ctx_info["pct"]
        if cp is not None:
            cp_r = int(round(cp))
            ex200 = bool(ctx_info["exceeds_200k"])
            slot = "alert" if (cp_r >= 90 or (ex200 and cp_r >= 75)) else ("warn" if (cp_r >= 75 or ex200) else "ctx")
            val_role = "acc" if slot in ("warn", "alert") else "val"
            ex_tag = [(" !200k", "warn_acc")] if ex200 else []
            ex_bang = [("!", "warn_acc")] if ex200 else []

            tiers: list[list[tuple[str, str]]] = [
                [(L["context"], "lbl"), (f"{cp_r}%", val_role), *ex_tag],
                [(L["ctx"], "lbl"), (f"{cp_r}%", val_role), *ex_tag],
                [(f"{cp_r}%", val_role), *ex_tag],
                [(f"{cp_r}%", val_role), *ex_bang],
            ]
            _reg("context", IC["context"], tiers, slot, bold_val=True)
        else:
            _reg("context", IC["context"], [[("Faiz", "val")]], "ctx", bold_val=True)

    # 2. Prompt Cache (Silent-When-Healthy: clean hit % when warm; surfaces TTL/cold! only when cooling)
    if m_cache:
        if cache_hit is not None:
            if cache_age is not None and cache_age >= 240:
                c_slot, ttl_full, ttl_short, ttl_role = "alert", L["cold"], L["cold"], "acc"
            elif cache_age is not None and cache_age >= 180:
                rem_s = cm.fmt_ttl_countdown(cache_age, tight=False)
                rem_t = cm.fmt_ttl_countdown(cache_age, tight=True)
                c_slot, ttl_full, ttl_short, ttl_role = "warn", f"TTL {rem_s}", rem_t, "acc"
            elif cache_hit < 50:
                c_slot, ttl_full, ttl_short, ttl_role = "warn", "low!", "!", "acc"
            else:
                c_slot, ttl_full, ttl_short, ttl_role = "ok", "", "", "dim"
            v_role = "acc" if c_slot in ("warn", "alert") else "val"
            pct_1 = f"{cache_hit:.1f}%"
            pct_0 = f"{int(round(cache_hit))}%"

            tiers = []
            if ttl_full:
                tiers.append([(L["cache"], "lbl"), (pct_1, v_role), (" ∙ ", "dim"), (ttl_full, ttl_role)])
                tiers.append([(pct_1, v_role), (" ", "dim"), (ttl_short, ttl_role)])
                tiers.append([(pct_0, v_role), (" ", "dim"), (ttl_short, ttl_role)])
            else:
                tiers.append([(L["cache"], "lbl"), (pct_1, v_role)])
            tiers.append([(pct_1, v_role)])
            tiers.append([(pct_0, v_role)])
            _reg("cache", IC["cache"], tiers, c_slot, trim_key="cache_alert" if c_slot in ("warn", "alert") else "cache")
        elif ctx_info["pct"] is not None:
            _reg("cache", IC["cache"], [[(L["cache"], "lbl"), ("--", "dim")], [("--", "dim")]], "muted")

    # 3. Live Token Speed (clean tok/s only; no per-turn output token noise)
    if m_speed:
        if live_tps is not None and live_tps > 0:
            s_slot = "alert" if live_tps < 10 else ("warn" if live_tps < 25 else "base")
            v_role = "acc" if s_slot in ("warn", "alert") else "val"
            tiers = [
                [(L["speed"], "lbl"), (f"{live_tps} tok/s", v_role)],
                [(f"{live_tps} tok/s", v_role)],
                [(f"{live_tps}t/s", v_role)],
            ]
            _reg("speed", IC["speed"], tiers, s_slot)
        elif ctx_info["pct"] is not None:
            _reg("speed", IC["speed"], [[(L["speed"], "lbl"), ("--", "dim")], [("--", "dim")]], "muted")

    # 4. Quota (Sub Mode) vs GCP ADC 60s Rate (GCP Mode — strictly isolated!)
    in_q = payload.get("quota") if isinstance(payload.get("quota"), dict) else {}

    def _in_pct(key: str) -> float | None:
        o = in_q.get(key)
        if isinstance(o, dict) and isinstance(o.get("remaining_fraction"), (int, float)):
            return max(0.0, min(100.0, float(o["remaining_fraction"]) * 100.0))
        return None

    def _in_reset_sec(key: str) -> int | None:
        o = in_q.get(key)
        if not isinstance(o, dict):
            return None
        ris = o.get("reset_in_seconds")
        if isinstance(ris, (int, float)) and not isinstance(ris, bool):
            return max(0, int(ris))
        rt = o.get("reset_time")
        ep = cm.parse_iso_epoch(rt)
        return max(0, ep - now_ts) if ep is not None else None

    if m_quota:
        if is_gcp_mode:
            gcp_tpm, gcp_rpm, gcp_cids = cm.aggregate_gcp_60s(os.path.join(cache_dir, "gcp_win"), now_ts)
            gc = int(usage.get("gcp_count") or 0)
            gcp_procs = max(gc, gcp_cids, 1)
            adc_ok = usage.get("adc_ok")
            tpm_w = int(env.get("FAIZ_GCP_TPM_WARN") or 1_000_000)
            tpm_a = int(env.get("FAIZ_GCP_TPM_ALERT") or 2_000_000)
            rpm_w = int(env.get("FAIZ_GCP_RPM_WARN") or 12)
            rpm_a = int(env.get("FAIZ_GCP_RPM_ALERT") or 20)
            if adc_ok is False:
                g_slot = "alert"
                tiers = [
                    [("GCP ", "lbl"), ("!ADC", "acc"), (f" ∙ {gcp_procs}p", "dim")],
                    [("!ADC", "acc"), (f" {gcp_procs}p", "dim")],
                    [("!ADC", "acc")],
                ]
            elif gcp_tpm >= tpm_a or gcp_rpm >= rpm_a:
                g_slot = "alert"
                rate = f"{cm.fmt_tokens(gcp_tpm)}∙{gcp_rpm}r"
                tiers = [
                    [("GCP 60s ", "lbl"), (rate, "acc"), (f" ∙ {gcp_procs}p", "dim")],
                    [("GCP ", "lbl"), (rate, "acc"), (f" {gcp_procs}p", "dim")],
                    [(rate, "acc"), (f" {gcp_procs}p", "dim")],
                    [(rate, "acc")],
                ]
            elif gcp_tpm >= tpm_w or gcp_rpm >= rpm_w:
                g_slot = "warn"
                rate = f"{cm.fmt_tokens(gcp_tpm)}∙{gcp_rpm}r"
                tiers = [
                    [("GCP 60s ", "lbl"), (rate, "acc"), (f" ∙ {gcp_procs}p", "dim")],
                    [("GCP ", "lbl"), (rate, "acc"), (f" {gcp_procs}p", "dim")],
                    [(rate, "acc"), (f" {gcp_procs}p", "dim")],
                    [(rate, "acc")],
                ]
            elif gcp_tpm == 0 and gcp_rpm == 0:
                g_slot = "gcp"
                tiers = [
                    [("GCP 60s ", "lbl"), ("Idle", "val"), (f" ∙ {gcp_procs}p", "dim")],
                    [("GCP ", "lbl"), ("Idle", "val"), (f" {gcp_procs}p", "dim")],
                    [("Idle", "val"), (f" {gcp_procs}p", "dim")],
                    [("Idle", "val")],
                ]
            else:
                g_slot = "gcp"
                rate = f"{cm.fmt_tokens(gcp_tpm)}∙{gcp_rpm}r"
                tiers = [
                    [("GCP 60s ", "lbl"), (rate, "val"), (f" ∙ {gcp_procs}p", "dim")],
                    [("GCP ", "lbl"), (rate, "val"), (f" {gcp_procs}p", "dim")],
                    [(rate, "val"), (f" {gcp_procs}p", "dim")],
                    [(rate, "val")],
                ]
            _reg("gcp", IC["gcp"], tiers, g_slot, bold_val=True)

            # GCP channel burn capsule
            burn_obj = usage.get("burn") if isinstance(usage.get("burn"), dict) else {}
            by_ch = burn_obj.get("by_channel") if isinstance(burn_obj.get("by_channel"), dict) else {}
            gcp_ch = by_ch.get("gcp") if isinstance(by_ch.get("gcp"), dict) else {}
            b1h = int(gcp_ch.get("tokens_1h") or 0)
            b24h = int(gcp_ch.get("tokens_24h") or 0)
            proj = (
                env.get("FAIZ_GCP_PROJECT")
                or env.get("GOOGLE_CLOUD_PROJECT")
                or usage.get("adc_project_id")
                or ""
            ).strip()
            proj_s = cm.truncate_to_width(proj, 14) if proj else "GCP"
            b_tiers = [
                [(f"{proj_s} ", "lbl"), (cm.fmt_tokens(b1h), "val"), (f"/{cm.fmt_tokens(b24h)}", "dim")],
                [(cm.fmt_tokens(b1h), "val"), (f"/{cm.fmt_tokens(b24h)}", "dim")],
                [(cm.fmt_tokens(b1h), "val")],
            ]
            _reg("gcp_burn", IC["gcp_burn"], b_tiers, "base")
        else:
            u_rst5 = usage.get("sub_5h_reset_at_epoch")
            u_rstwk = usage.get("sub_wk_reset_at_epoch")
            u_5h_exp = isinstance(u_rst5, int) and u_rst5 > 0 and now_ts >= u_rst5 + 60
            u_wk_exp = isinstance(u_rstwk, int) and u_rstwk > 0 and now_ts >= u_rstwk + 60
            u_pro5 = 100.0 if (u_5h_exp and usage.get("sub_5h_pct") is not None) else usage.get("sub_5h_pct")
            u_prowk = 100.0 if (u_wk_exp and usage.get("sub_wk_pct") is not None) else usage.get("sub_wk_pct")

            prowk = _in_pct("gemini-weekly")
            if prowk is None:
                prowk = u_prowk
            pro5 = _in_pct("gemini-5h")
            if pro5 is None:
                pro5 = u_pro5
            if prowk is not None and prowk <= 0:
                pro5 = 0.0
            rem5_sec = _in_reset_sec("gemini-5h")
            if rem5_sec is None and isinstance(u_rst5, int) and u_rst5 > 0 and not u_5h_exp:
                rem5_sec = max(0, u_rst5 - now_ts)
            pace5 = cm.compute_quota_pace(pro5, rem5_sec, cm.WINDOW_5H_SECONDS)

            cla_wk = _in_pct("3p-weekly")
            if cla_wk is None:
                cla_wk = usage.get("claude_wk_pct")
            cla5 = _in_pct("3p-5h")
            if cla5 is None:
                cla5 = usage.get("claude_5h_pct")
            if cla_wk is not None and cla_wk <= 0:
                cla5 = 0.0
            cla_rem5 = _in_reset_sec("3p-5h")
            cla_pace5 = cm.compute_quota_pace(cla5, cla_rem5, cm.WINDOW_5H_SECONDS)

            def _build_pool(
                cap_id: str,
                name: str,
                short_name: str,
                icon: str,
                p5: float | None,
                pwk: float | None,
                rem_s: int | None,
                pace: dict | None,
                is_active: bool,
                active_slot: str,
            ) -> None:
                if p5 is None and pwk is None:
                    if cap_id == "gemini":
                        _reg(cap_id, icon, [[(L["sync"], "dim")], [("--", "dim")]], "muted")
                    return
                vals = [x for x in (p5, pwk) if x is not None]
                min_v = min(vals)
                over = bool(pace and pace["show_eta"])
                is_alert = (p5 is not None and p5 < 20) or min_v < 15
                is_warn = (p5 is not None and p5 < 40) or over
                if is_alert:
                    slot = "alert"
                elif is_warn:
                    slot = "warn"
                elif is_active:
                    slot = active_slot
                else:
                    slot = "idle"

                # TrueColor uses tinted surface + luminance contrast (ZERO '*').
                # Only non-TrueColor ANSI mode adds subtle '•' for active pool.
                act_mark = "•" if (is_active and not has_tc) else ""
                v_role = "acc" if slot in ("warn", "alert") else ("val" if is_active else "lbl")
                lbl_role = "lbl" if is_active else "dim"
                eta_part = [(f" ↑~{cm.fmt_duration(pace['runs_out_seconds'])}!", "acc")] if (over and pace and pace.get("runs_out_seconds") is not None) else []
                # Silent-when-healthy reset countdown: only surface (↻...) when 5h quota is in red alert (<20%)
                low_5h = p5 is not None and p5 < 20.0
                rst_part = [(f"(↻{cm.fmt_duration(rem_s)})", "acc")] if (low_5h and rem_s and rem_s > 0) else []

                # Smart silent folding for untouched inactive full pools (both 5h & W == 100%)
                both_full = (p5 is not None and p5 >= 99.95) and (pwk is None or pwk >= 99.95)
                if not is_active and both_full and not over:
                    tiers = [
                        [(f"{name} ", "dim"), (L["full"], "lbl")],
                        [("100%", "dim")],
                    ]
                    _reg(cap_id, icon, tiers, "idle", bold_val=False, trim_key=f"{cap_id}_idle")
                    return

                p5_ex = f"{cm.fmt_quota_pct(p5, q_prec, False)}%" if p5 is not None else "--"
                p5_1dp = f"{cm.fmt_quota_pct(p5, '1dp', False)}%" if p5 is not None else "--"
                p5_int = f"{cm.fmt_quota_pct(p5, 'int', True)}%" if p5 is not None else "--"
                pwk_ex = f"{cm.fmt_quota_pct(pwk, q_prec, False)}%" if pwk is not None else None
                pwk_1dp = f"{cm.fmt_quota_pct(pwk, '1dp', False)}%" if pwk is not None else None
                pwk_int = f"{cm.fmt_quota_pct(pwk, 'int', True)}%" if pwk is not None else None

                wide_quota = eff_cols >= 100
                tiers = []
                if is_active:
                    if wide_quota:
                        # Wide desktop (>=100c): clean 5h / W (reset countdown surfaces only if 5h < 20%)
                        t4 = [(f"{name}{act_mark} ", lbl_role), ("5h ", "dim"), (p5_ex, v_role), *rst_part]
                        if pwk_ex is not None:
                            t4 += [(" ∙ W ", "dim"), (pwk_ex, v_role)]
                        t4 += eta_part
                        tiers.append(t4)
                    # Dual-pool friendly split tier (no 5h / W; reset countdown still surfaces on <20% red alert)
                    t3 = [(f"{name}{act_mark} ", lbl_role), (p5_1dp, v_role), *rst_part]
                    if pwk_1dp is not None:
                        t3 += [("∙", "dim"), (pwk_1dp, v_role)]
                    t3 += eta_part
                    tiers.append(t3)
                    t2 = [(f"{short_name}{act_mark} ", lbl_role), (p5_1dp, v_role), *rst_part]
                    if pwk_1dp is not None:
                        t2 += [("∙", "dim"), (pwk_1dp, v_role)]
                    t2 += eta_part
                    tiers.append(t2)
                    t1 = ([(act_mark, lbl_role)] if act_mark else []) + [(p5_int, v_role), *rst_part]
                    if pwk_int is not None:
                        t1 += [("∙", "dim"), (pwk_int, v_role)]
                    t1 += eta_part
                    tiers.append(t1)
                    tiers.append(([(act_mark, lbl_role)] if act_mark else []) + [(p5_int, v_role), *rst_part, *eta_part])
                else:
                    # Inactive non-full pool: stays compact & dimmed
                    if wide_quota:
                        t4 = [(f"{name} 5h ", "dim"), (p5_1dp, v_role)]
                        if pwk_1dp is not None:
                            t4 += [(" ∙ W ", "dim"), (pwk_1dp, v_role)]
                        t4 += eta_part
                        tiers.append(t4)
                    t3 = [(f"{name} ", "dim"), (p5_1dp, v_role)]
                    if pwk_1dp is not None:
                        t3 += [("∙", "dim"), (pwk_1dp, v_role)]
                    t3 += eta_part
                    tiers.append(t3)
                    t2 = [(f"{short_name} ", "dim"), (p5_int, v_role)]
                    if pwk_int is not None:
                        t2 += [("∙", "dim"), (pwk_int, v_role)]
                    t2 += eta_part
                    tiers.append(t2)
                    t1 = [(p5_int, v_role)]
                    if pwk_int is not None:
                        t1 += [("∙", "dim"), (pwk_int, v_role)]
                    tiers.append(t1)
                    tiers.append([(p5_int, v_role)])
                _reg(cap_id, icon, tiers, slot, bold_val=is_active, trim_key=cap_id if is_active else f"{cap_id}_idle")

            _build_pool(
                "gemini", "Gemini", "Gem", IC["gemini"],
                pro5, prowk, rem5_sec, pace5,
                is_active=(active_family == "gemini" or active_family is None),
                active_slot="gem_active",
            )
            _build_pool(
                "claude", "Claude", "Cla", IC["claude"],
                cla5, cla_wk, cla_rem5, cla_pace5,
                is_active=(active_family == "3p"),
                active_slot="cla_active",
            )

    # 5. Session Burn / Secondary Metric (clean current-session total; 1h/24h burn stays in GCP mode & faiz-ops)
    if m_sess:
        tot_in = cw_obj.get("total_input_tokens")
        tot_out = cw_obj.get("total_output_tokens")
        sess_tok = (int(tot_in or 0) + int(tot_out or 0)) if (tot_in is not None or tot_out is not None) else None
        tok1h = usage.get("tokens_1h")
        if sec_metric == "burn" and (sess_tok is not None or tok1h is not None):
            b_full = cm.fmt_session_tokens(sess_tok, tight=False) if sess_tok is not None else f"{cm.fmt_tokens(tok1h)}/h"
            b_tight = cm.fmt_session_tokens(sess_tok, tight=True) if sess_tok is not None else f"{cm.fmt_tokens(tok1h)}/h"
            tiers = [
                [(L["session"], "lbl"), (b_full, "val")],
                [(L["sess"], "lbl"), (b_full, "val")],
                [(b_full, "val")],
                [(b_tight, "val")],
            ]
            _reg("sessions", IC["sessions"], tiers, "base")
        else:
            pc = usage.get("sub_count")
            gc = usage.get("gcp_count") or 0
            if pc is not None:
                _reg("sessions", IC["sessions"], [
                    [(L["sess"], "lbl"), (f"{pc}∙{gc}", "val")],
                    [(f"{pc}∙{gc}", "val")],
                ], "base")

    # 6. Pure-stdin Agent Approval / Error (priority=-1 outranks background watchdog alerts) & Orchestrator badge
    agent_state = str(payload.get("agent_state") or "").lower()
    m_disp = str(model_obj.get("display_name") or model_obj.get("id") or "")
    if "confirm" in agent_state or "approv" in agent_state or "needs" in agent_state:
        stdin_alerts.append({"level": "alert", "msg": L["approval"], "priority": -1})
    elif "error" in agent_state:
        stdin_alerts.append({"level": "alert", "msg": L["error"], "priority": -1})
    elif "orchestrator" in m_disp.lower():
        short_m = cm.truncate_to_width(m_disp.replace("Orchestrator", "Orch"), 18)
        _reg("orch", IC["orch"], [[(short_m, "val")], [("Orch", "val")]], "ctx")

    return caps, stdin_alerts


def _fit_split_row(
    left_caps: list[dict],
    right_caps: list[dict],
    eff_cols: int,
    style: str,
    sep_w: int,
) -> list[tuple[list[tuple[dict, list[tuple[str, str]]]], list[tuple[dict, list[tuple[str, str]]]]]]:
    """Independently step down capsules in a single Split-Rail row until it fits eff_cols.

    Returns 1 row [(left, right)] normally, or 2 rows if ultra-narrow (<36c) requires wrapping.
    """
    if not left_caps and not right_caps:
        return []

    all_caps = [*left_caps, *right_caps]
    n_left = len(left_caps)
    idxs = [0] * len(all_caps)

    def _side_w(start: int, end: int) -> int:
        cnt = end - start
        if cnt <= 0:
            return 0
        total = 0
        for i in range(start, end):
            c = all_caps[i]
            total += _tier_width(c["icon"], c["tiers"][idxs[i]], style)
        return total + (cnt - 1) * sep_w

    def _row_w() -> int:
        lw = _side_w(0, n_left)
        rw = _side_w(n_left, len(all_caps))
        if lw > 0 and rw > 0:
            return lw + sep_w + rw
        return lw + rw

    # Step down balanced across tiers: trim verbose labels across the row before sacrificing
    # real metrics (like Cache TTL or decimal precision) on any single capsule.
    while _row_w() > eff_cols:
        best_i = -1
        best_score = (-999, -1, -1, -1)
        for i, c in enumerate(all_caps):
            ti = idxs[i]
            if ti + 1 >= len(c["tiers"]):
                continue
            cur_w = _tier_width(c["icon"], c["tiers"][ti], style)
            nxt_w = _tier_width(c["icon"], c["tiers"][ti + 1], style)
            gain = cur_w - nxt_w
            prio = TRIM_PRIORITY.get(c["trim_key"], 50)
            eff_depth = ti - (1 if c["trim_key"].endswith("_idle") else 0)
            score = (-eff_depth, prio, gain, cur_w)
            if score > best_score:
                best_score = score
                best_i = i
        if best_i == -1:
            break
        idxs[best_i] += 1

    # If it fits on 1 line, done!
    if _row_w() <= eff_cols:
        left_res = [(all_caps[i], all_caps[i]["tiers"][idxs[i]]) for i in range(n_left)]
        right_res = [(all_caps[i], all_caps[i]["tiers"][idxs[i]]) for i in range(n_left, len(all_caps))]
        return [(left_res, right_res)]

    # Ultra-narrow fallback: split left and right onto 2 separate lines if both exist
    if n_left > 0 and n_left < len(all_caps):
        out_rows = []
        for group in (left_caps, right_caps):
            out_rows.extend(_fit_split_row(group, [], eff_cols, style, sep_w))
        return out_rows

    # Single-group clamp guarantee: clamp each pill proportionally to <= eff_cols
    cnt = len(all_caps)
    per_b = max(4, (eff_cols - (cnt - 1) * sep_w) // cnt)
    clamped = []
    used = 0
    for i, c in enumerate(all_caps):
        rem_items = cnt - i
        rem_w = eff_cols - used - (rem_items - 1) * sep_w
        if rem_w < 4:
            break
        parts = c["tiers"][idxs[i]]
        pw = _tier_width(c["icon"], parts, style)
        budget = min(pw, max(per_b, rem_w // rem_items)) if pw > rem_w else pw
        budget = min(budget, rem_w)
        c_parts = _clamp_parts(c["icon"], parts, budget, style)
        clamped.append((c, c_parts))
        used += _tier_width(c["icon"], c_parts, style) + sep_w
    return [(clamped, [])]


def _render_pill(
    cap: dict,
    parts: list[tuple[str, str]],
    pal: dict,
    style: str,
    tc: bool,
    cap_cols: dict,
    color_mode: str,
    row_slot: str,
) -> str:
    icon = cap["icon"]
    plain = _parts_plain(icon, parts)
    c_tok = str(cap_cols.get(cap["cap_id"], "auto")).lower()
    if c_tok != "auto" and c_tok in ROW_TOKEN_TO_SLOT:
        slot = ROW_TOKEN_TO_SLOT[c_tok]
    elif color_mode == "row" and row_slot and cap["slot"] not in ("warn", "alert"):
        slot = row_slot
    else:
        slot = cap["slot"]

    sp = pal.get(slot, pal["base"])
    bg_rgb, acc_rgb, val_rgb, brd_rgb, c16 = sp

    if style == "minimal" or not tc:
        return f"{c16}{plain}{RST}" if c16 else plain

    lbl_rgb = pal["lbl"]
    dim_rgb = pal["dim"]
    warn_rgb = pal["warn"][1]
    # Keep true brand icon color even when quota pool is idle (e.g. Claude '✻' stays warm orange!)
    icon_rgb = acc_rgb if slot in ("warn", "alert", "muted") else pal["icons"].get(cap["cap_id"], acc_rgb)
    bold_pfx = "1;" if (cap.get("bold_val") and slot not in ("idle", "muted")) else ""

    use_bg = style in ("pill_flat", "pill_round", "capsule", "powerline", "pill")
    bg_code = f"\x1b[48;2;{bg_rgb}m" if use_bg else ""

    segs = []
    if icon:
        segs.append(f"\x1b[0;{('48;2;' + bg_rgb + ';') if use_bg else ''}38;2;{icon_rgb}m{icon} ")

    for txt, role in parts:
        if role == "lbl":
            fg = lbl_rgb
            b = ""
        elif role == "dim":
            fg = dim_rgb
            b = ""
        elif role == "warn_acc":
            fg = warn_rgb
            b = "1;"
        elif role == "acc":
            fg = acc_rgb
            b = "1;"
        else:
            fg = val_rgb
            b = bold_pfx
        if use_bg:
            segs.append(f"\x1b[0;48;2;{bg_rgb};{b}38;2;{fg}m{txt}")
        else:
            segs.append(f"\x1b[0;{b}38;2;{fg}m{txt}")

    inner = "".join(segs)

    if style == "pill_flat":
        return f"{bg_code} {inner}{bg_code} {RST}"
    if style == "pill_round":
        return f"\x1b[0;38;2;{bg_rgb}m\ue0b6{bg_code}{inner}\x1b[0;38;2;{bg_rgb}m\ue0b4{RST}"
    if style == "capsule":
        return f"\x1b[0;38;2;{bg_rgb}m\ue0b6{bg_code} {inner}{bg_code} \x1b[0;38;2;{bg_rgb}m\ue0b4{RST}"
    if style == "powerline":
        return f"\x1b[0;38;2;{bg_rgb}m\ue0b6{bg_code} {inner}{bg_code} \x1b[0;38;2;{bg_rgb}m\ue0b4{RST}"
    if style == "pill":
        return f"\x1b[0;48;2;{bg_rgb};38;2;{icon_rgb}m▎{bg_code} {inner}{bg_code} {RST}"
    if style == "outline":
        return f"\x1b[0;38;2;{brd_rgb}m[ {inner}\x1b[0;38;2;{brd_rgb}m ]{RST}"
    if style == "ghost":
        return f"\x1b[0;38;2;{brd_rgb}m[{inner}\x1b[0;38;2;{brd_rgb}m]{RST}"
    # clean (borderless)
    return f"{inner}{RST}"


def render_statusline(
    payload: dict,
    *,
    cfg: dict | None = None,
    usage: dict | None = None,
    alerts: list[dict] | None = None,
    env: dict[str, str] | None = None,
    now_ts: int | None = None,
    cache_dir: str | None = None,
    entry_bin: str = "",
) -> str:
    """Pure, deterministic Split-Rail Micro-Pills renderer (zero network, read-only alerts.d)."""
    active_env = env if env is not None else os.environ
    if active_env.get("FAIZ_STATUSLINE_SILENT") == "1":
        return ""
    home = active_env.get("HOME") or os.path.expanduser("~")
    c_dir = cache_dir or os.path.join(home, ".agents", "cache")
    now = int(time.time()) if now_ts is None else int(now_ts)

    if cfg is None:
        cfg_path = active_env.get("FAIZ_STATUSLINE_CONFIG") or os.path.join(home, ".agents", "statusline_config.json")
        cfg = _safe_json_file(cfg_path)
    usage_path = os.path.join(c_dir, "usage_snapshot.json")
    if usage is None:
        usage = _safe_json_file(usage_path)

    is_gcp_mode = active_env.get("AGY_ADC_AUTH") == "1"
    in_q = payload.get("quota") if isinstance(payload.get("quota"), dict) else {}
    has_in_q = any(isinstance(in_q.get(k), dict) and "remaining_fraction" in in_q[k] for k in ("gemini-5h", "gemini-weekly", "3p-5h", "3p-weekly"))

    _maybe_trigger_bg_refresh(
        env=active_env,
        cache_dir=c_dir,
        usage_cache=usage_path,
        has_stdin_quota=has_in_q,
        is_gcp_mode=is_gcp_mode,
        now_ts=now,
        entry_bin=entry_bin,
    )

    theme_name = str(cfg.get("theme") or "google").lower()
    has_tc = _detect_truecolor(active_env, theme_name)
    pal = THEMES.get(theme_name, THEMES["google"])
    req_style = str(cfg.get("style") or "pill_flat").lower()
    eff_style = req_style if has_tc else "minimal"
    narrow_cfg = str(cfg.get("narrow_style") or "auto").lower()
    color_mode = str(cfg.get("color_mode") or "semantic").lower()
    row_colors = cfg.get("row_colors") if isinstance(cfg.get("row_colors"), list) and cfg.get("row_colors") else ["blue"]
    cap_cols = cfg.get("capsule_colors") if isinstance(cfg.get("capsule_colors"), dict) else {}
    top_gap = bool(cfg.get("top_gap", False))
    lg_raw = cfg.get("line_gap", "blank")
    if isinstance(lg_raw, bool):
        line_gap = "blank" if lg_raw else "none"
    else:
        lg_s = str(lg_raw or "none").strip().lower()
        line_gap = "blank" if lg_s in ("blank", "on") else ("rule" if lg_s == "rule" else "none")
    mobile_rows = str(cfg.get("mobile_rows") or "2")

    term_cols = _resolve_term_width(payload, cfg, active_env)
    t_path = _resolve_transcript_path(payload, active_env, home)

    if term_cols < 58 and has_tc and narrow_cfg in ("pill_flat", "pill_round", "stream", "clean", "outline", "capsule"):
        render_style = narrow_cfg
    else:
        render_style = eff_style

    is_stream_style = render_style in ("stream", "clean")
    is_pill_style = render_style in ("pill_flat", "pill_round", "capsule", "powerline", "pill")
    # Align cleanly with agy native header ('? for shortcuts ... high' spans cols 1..term_cols-2):
    # - Borderless stream/clean: 1-space left inset + inner width (term_cols - 2) -> lands exactly on col 1..term_cols-2
    # - Pill styles: pill's own 1-space bg padding sits at col 0 (icon at col 1), right pill edge at term_cols-2 (width = term_cols - 1)
    left_inset = " " if (is_stream_style or render_style == "minimal") and term_cols >= 24 else ""
    eff_cols = max(20, term_cols - 2) if left_inset else max(20, term_cols - 1)

    caps, stdin_alerts = _build_tiered_capsules(
        payload, usage, cfg, active_env,
        now_ts=now, eff_cols=eff_cols, is_gcp_mode=is_gcp_mode, cache_dir=c_dir,
        t_path=t_path, has_tc=has_tc, style=render_style,
    )
    if not caps and not stdin_alerts:
        return ""

    # Organize capsules into semantic Split-Rail rows (ZERO rigid grid!)
    def _pick(*ids: str) -> list[dict]:
        return [caps[i] for i in ids if i in caps]

    row_specs: list[tuple[list[dict], list[dict]]] = []
    if (is_stream_style and eff_cols >= 112) or (is_pill_style and eff_cols >= 126):
        # Wide desktop: crisp single-line Split-Rail (stream >=112c, pills >=126c)
        left_all = _pick("context", "cache", *(["gcp", "gcp_burn"] if is_gcp_mode else ["gemini", "claude"]))
        if "orch" in caps:
            left_all.append(caps["orch"])
        row_specs.append((left_all, _pick("speed", "sessions")))
    elif eff_cols < 46 and mobile_rows == "3":
        row_specs.append((_pick("context"), _pick("speed")))
        row_specs.append((_pick("cache"), _pick("sessions")))
        if is_gcp_mode:
            row_specs.append((_pick("gcp"), _pick("gcp_burn")))
        else:
            row_specs.append((_pick("gemini"), _pick("claude")))
    else:
        r1_left = _pick("context", "cache")
        if "orch" in caps and eff_cols >= 104:
            r1_left.append(caps["orch"])
        r1_right = _pick("speed")
        row_specs.append((r1_left, r1_right))

        if is_gcp_mode:
            if eff_cols >= 62:
                row_specs.append((_pick("gcp", "gcp_burn"), _pick("sessions")))
            else:
                row_specs.append((_pick("gcp"), _pick("gcp_burn") or _pick("sessions")))
        else:
            row_specs.append((_pick("gemini", "claude"), _pick("sessions")))

    if render_style == "minimal":
        sep_str = " | " if eff_cols >= 50 else " "
        sep_w = cm.disp_width(sep_str)
        sep_ansi = sep_str
    elif is_stream_style:
        # Strict 1-cell ASCII '|' (eaw=Na) avoids zh_CN.UTF-8 2-cell width drift!
        sep_str = " | " if eff_cols >= 44 else " ∙ "
        sep_w = cm.disp_width(sep_str)
        sep_ansi = f"\x1b[0;38;2;{pal['sep']}m{sep_str}{RST}"
    else:
        sep_str = " "
        sep_w = 1
        sep_ansi = " "

    fitted_rows: list[tuple[list[tuple[dict, list[tuple[str, str]]]], list[tuple[dict, list[tuple[str, str]]]]]] = []
    for l_caps, r_caps in row_specs:
        if not l_caps and not r_caps:
            continue
        fitted_rows.extend(_fit_split_row(l_caps, r_caps, eff_cols, render_style, sep_w))

    rendered_rows = []
    for ri, (l_items, r_items) in enumerate(fitted_rows):
        row_tok = str(row_colors[ri % len(row_colors)]).lower()
        row_slot = ROW_TOKEN_TO_SLOT.get(row_tok, "base") if color_mode == "row" else ""
        l_segs = [_render_pill(c, p, pal, render_style, has_tc, cap_cols, color_mode, row_slot) for c, p in l_items]
        r_segs = [_render_pill(c, p, pal, render_style, has_tc, cap_cols, color_mode, row_slot) for c, p in r_items]
        l_w = sum(_tier_width(c["icon"], p, render_style) for c, p in l_items) + max(0, len(l_items) - 1) * sep_w
        r_w = sum(_tier_width(c["icon"], p, render_style) for c, p in r_items) + max(0, len(r_items) - 1) * sep_w

        l_str = sep_ansi.join(l_segs)
        r_str = sep_ansi.join(r_segs)
        if l_str and r_str:
            gap = max(1, eff_cols - l_w - r_w)
            rendered_rows.append(f"{left_inset}{l_str}{' ' * gap}{r_str}")
        elif l_str:
            rendered_rows.append(f"{left_inset}{l_str}")
        elif r_str:
            rendered_rows.append(f"{left_inset}{r_str}")

    top_rule = f"{left_inset}\x1b[38;2;{pal['sep']}m{'─' * eff_cols}{RST}" if has_tc else f"{left_inset}{'-' * eff_cols}"
    mid_rule = f"{left_inset}\x1b[38;2;{pal['sep']}m{'╌' * eff_cols}{RST}" if has_tc else f"{left_inset}{'-' * eff_cols}"

    # Auto-collapse blank spacer on narrow/3+ row mobile layouts so height never explodes to 5-6 lines
    eff_line_gap = "none" if (len(rendered_rows) >= 3 or eff_cols < 46) else line_gap

    if eff_line_gap == "blank" and len(rendered_rows) > 1:
        body = "\n\n".join(rendered_rows)
    elif eff_line_gap == "rule" and len(rendered_rows) > 1:
        body = f"\n{mid_rule}\n".join(rendered_rows)
    else:
        body = "\n".join(rendered_rows)

    out_lines = [top_rule, body] if (top_gap and body) else ([body] if body else [])

    # Silent-until-triggered alerts strip (stdin agent alerts + read-only alerts.d)
    if alerts is None:
        alerts_dir = active_env.get("FAIZ_ALERTS_DIR") or os.path.join(c_dir, "alerts.d")
        disk_alerts = read_alerts_dir(alerts_dir, now)
    else:
        disk_alerts = list(alerts)

    all_alerts = sorted([*stdin_alerts, *disk_alerts], key=lambda a: (a.get("priority", 2), a.get("msg", "")))
    if all_alerts:
        icon_pack_name = str(cfg.get("icons") or "unicode").lower()
        if not has_tc and icon_pack_name == "nerd":
            icon_pack_name = "unicode"
        IC = ICON_PACKS.get(icon_pack_name, ICON_PACKS["unicode"])
        a_items = []
        used_w = 0
        pill_alert_bg = has_tc and render_style in ("pill_flat", "pill_round", "capsule", "powerline", "pill")
        # Every alert wrapper adds 2 cols (' txt ', '\ue0b6txt\ue0b4', or '[txt]')
        chrome_a = 2
        for a in all_alerts:
            lv = a.get("level", "warn")
            raw_msg = str(a.get("msg") or "").strip()
            if not raw_msg:
                continue
            pfx = f"{IC['agent']} " if (lv == "alert" and not raw_msg.startswith("!")) else ("" if raw_msg.startswith("!") else "! ")
            txt = f"{pfx}{raw_msg}"
            tw = cm.disp_width(txt) + chrome_a
            add_w = tw + (1 if a_items else 0)
            if used_w + add_w > eff_cols:
                if not a_items:
                    txt = cm.truncate_to_width(txt, max(4, eff_cols - chrome_a))
                    a_items.append((lv, txt))
                break
            a_items.append((lv, txt))
            used_w += add_w
        if a_items:
            if eff_line_gap == "blank" and pill_alert_bg and out_lines:
                out_lines.append("")
            if has_tc:
                a_rendered = []
                for lv, txt in a_items:
                    aslot = "alert" if lv == "alert" else ("warn" if lv == "warn" else "ctx")
                    abg, afg = pal[aslot][0], pal[aslot][1]
                    if render_style == "pill_round":
                        a_rendered.append(f"\x1b[0;38;2;{abg}m\ue0b6\x1b[48;2;{abg};1;38;2;{afg}m{txt}\x1b[0;38;2;{abg}m\ue0b4{RST}")
                    elif pill_alert_bg:
                        a_rendered.append(f"\x1b[0;48;2;{abg};1;38;2;{afg}m {txt} {RST}")
                    else:
                        a_rendered.append(f"\x1b[0;1;38;2;{afg}m[{txt}]{RST}")
                out_lines.append(left_inset + " ".join(a_rendered))
            else:
                out_lines.append(left_inset + " ".join(
                    f"\x1b[1;{'31' if lv == 'alert' else ('33' if lv == 'warn' else '36')}m[{txt}]{RST}"
                    for lv, txt in a_items
                ))

    return "\n".join(out_lines) + "\n"


def write_stdout_safe(text: str) -> None:
    if not text:
        return
    try:
        sys.stdout.write(text)
        sys.stdout.flush()
    except BrokenPipeError:
        os._exit(0)
    except OSError as exc:
        if exc.errno == errno.EPIPE:
            os._exit(0)
        os._exit(0)


def run_stdin_statusline(entry_bin: str = "") -> None:
    try:
        payload = read_stdin_fast(timeout_s=1.0)
        out = render_statusline(payload, entry_bin=entry_bin)
        write_stdout_safe(out)
    except BrokenPipeError:
        os._exit(0)
    except BaseException:
        os._exit(0)
