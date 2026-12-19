"""A-Strict (<60ms) Geometry-First StatusLine renderer for Antigravity CLI (agy).

Sunset When: Antigravity CLI (`agy`) natively renders split-pane matrices, inline quota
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

THEMES = {
    "google": {
        "glass_bg": "48;51;58", "glass_lbl": "172;180;194", "glass_val": "238;240;244",
        "ghost_brd": "107;114;128",
        "base": ("60;64;67", "232;234;237", "138;180;248", "48;51;58", "172;180;194", "238;240;244", "84;108;150", ""),
        "ctx": ("23;78;166", "248;249;250", "138;180;248", "35;45;64", "156;172;198", "238;243;252", "84;108;150", "\x1b[36m"),
        "ok": ("13;101;45", "248;249;250", "129;201;149", "27;52;38", "162;204;178", "234;248;239", "78;132;98", "\x1b[32m"),
        "warn": ("251;188;4", "32;33;36", "250;204;107", "60;50;26", "214;196;150", "252;218;140", "158;134;72", "\x1b[33m"),
        "alert": ("165;14;14", "248;249;250", "242;139;130", "64;30;31", "218;174;174", "250;228;226", "162;82;84", "\x1b[31m"),
        "muted": ("52;56;62", "189;193;198", "154;160;166", "42;45;52", "158;164;174", "218;222;228", "92;99;112", "\x1b[90m"),
    },
    "nord": {
        "glass_bg": "46;52;64", "glass_lbl": "152;163;184", "glass_val": "236;239;244",
        "ghost_brd": "107;114;128",
        "base": ("59;66;82", "229;233;240", "136;192;208", "46;52;64", "152;163;184", "236;239;244", "84;108;150", ""),
        "ctx": ("46;64;87", "236;239;244", "136;192;208", "46;64;87", "152;163;184", "236;239;244", "84;108;150", "\x1b[36m"),
        "ok": ("46;74;60", "236;239;244", "163;190;140", "46;74;60", "152;163;184", "236;239;244", "78;132;98", "\x1b[32m"),
        "warn": ("78;62;38", "242;212;152", "235;203;139", "78;62;38", "152;163;184", "242;212;152", "158;134;72", "\x1b[33m"),
        "alert": ("84;42;52", "248;220;224", "191;97;106", "84;42;52", "152;163;184", "248;220;224", "162;82;84", "\x1b[31m"),
        "muted": ("49;55;68", "165;175;194", "140;152;174", "49;55;68", "152;163;184", "165;175;194", "92;99;112", "\x1b[90m"),
    },
    "tokyo_night": {
        "glass_bg": "36;40;59", "glass_lbl": "136;148;186", "glass_val": "205;214;248",
        "ghost_brd": "107;114;128",
        "base": ("41;46;66", "205;214;248", "122;162;247", "36;40;59", "136;148;186", "205;214;248", "84;108;150", ""),
        "ctx": ("38;61;92", "205;214;248", "125;207;255", "38;61;92", "136;148;186", "205;214;248", "84;108;150", "\x1b[36m"),
        "ok": ("36;66;55", "205;214;248", "158;206;106", "36;66;55", "136;148;186", "205;214;248", "78;132;98", "\x1b[32m"),
        "warn": ("74;58;32", "236;188;118", "224;175;104", "74;58;32", "136;148;186", "236;188;118", "158;134;72", "\x1b[33m"),
        "alert": ("82;38;52", "255;212;222", "247;118;142", "82;38;52", "136;148;186", "255;212;222", "162;82;84", "\x1b[31m"),
        "muted": ("38;43;61", "146;158;194", "110;122;158", "38;43;61", "136;148;186", "146;158;194", "92;99;112", "\x1b[90m"),
    },
    "catppuccin": {
        "glass_bg": "49;50;68", "glass_lbl": "166;173;200", "glass_val": "205;214;244",
        "ghost_brd": "107;114;128",
        "base": ("62;64;86", "217;226;252", "137;180;250", "49;50;68", "166;173;200", "205;214;244", "84;108;150", ""),
        "ctx": ("42;68;86", "217;226;252", "137;220;235", "42;68;86", "166;173;200", "217;226;252", "84;108;150", "\x1b[36m"),
        "ok": ("42;74;56", "217;226;252", "166;227;161", "42;74;56", "166;173;200", "217;226;252", "78;132;98", "\x1b[32m"),
        "warn": ("80;66;38", "252;232;186", "249;226;175", "80;66;38", "166;173;200", "252;232;186", "158;134;72", "\x1b[33m"),
        "alert": ("86;40;56", "252;220;230", "243;139;168", "86;40;56", "166;173;200", "252;220;230", "162;82;84", "\x1b[31m"),
        "muted": ("50;52;70", "166;173;200", "147;153;178", "50;52;70", "166;173;200", "166;173;200", "92;99;112", "\x1b[90m"),
    },
}

ROW_TOKEN_TO_SLOT = {
    "blue": "ctx",
    "green": "ok",
    "yellow": "warn",
    "red": "alert",
    "slate": "base",
    "muted": "muted",
}

LANG_EN = {
    "context": "Context ", "ctx": "Ctx ", "cache": "Cache ", "c": "C ",
    "speed": "Speed ", "spd": "Spd ", "session": "Session ", "burn": "Burn ",
    "reset": "Reset ", "sess": "Sess ", "sync": "Quota syncing", "cold": " cold!",
    "live_tag": " · Live", "full": "Full", "soon": "Soon", "warn_sub": " !Sub",
    "approval": "APPROVAL", "error": "ERR",
}
LANG_ZH = {
    "context": "上下文 ", "ctx": "上 ", "cache": "缓存 ", "c": "缓",
    "speed": "速率 ", "spd": "速 ", "session": "本话 ", "burn": "消耗 ",
    "reset": "重置 ", "sess": "会话 ", "sync": "配额同步中", "cold": " 冷却!",
    "live_tag": " · 实时", "full": "满额", "soon": "重刷中", "warn_sub": " !低",
    "approval": "待审批", "error": "异常",
}

CAP_4X2_RANK = {
    "context": 0, "gemini": 1, "gcp": 1, "speed": 2, "claude": 3, "gcp_burn": 3,
    "cache": 4, "sessions": 5, "agent": 6,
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
) -> tuple[float | None, int | None, int | None]:
    """Read strictly the last 32KB of transcript_path for cache hit, TTL age, and live tok/s."""
    if not t_path:
        return (None, None, None)
    try:
        st = os.stat(t_path)
        size = st.st_size
        t_mtime = int(st.st_mtime)
        if size <= 0:
            return (None, None, None)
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
        return (None, None, None)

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
    for s in reversed(steps):
        if s["type"] == "PLANNER_RESPONSE" and (s["inp"] + s["cr"]) > 0:
            cache_hit = (s["cr"] / (s["inp"] + s["cr"])) * 100.0
            if s["ts"] is not None:
                cache_age = max(0, now_ts - s["ts"])
            break

    live_tps = None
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

    return (cache_hit, cache_age, live_tps)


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


def _item_plain(it: dict) -> str:
    icon = it.get("icon", "")
    body = "".join(p[0] for p in it["parts"])
    return f"{icon} {body}" if icon else body


def _cap_chrome(style: str) -> int:
    if style == "minimal":
        return 0
    if style == "ghost":
        return 2
    return 4


def _cap_width(it: dict, style: str) -> int:
    return cm.disp_width(_item_plain(it)) + int(it.get("pad", 0)) + _cap_chrome(style)


def _clamp_item(it: dict, budget: int, style: str) -> dict:
    chrome = _cap_chrome(style)
    ipx = 2 if it.get("icon") else 0
    txt_max = budget - chrome - ipx
    if txt_max <= 1:
        return {**it, "parts": [("…", "val")], "pad": 0}
    cur_w = sum(cm.disp_width(p[0]) for p in it["parts"])
    if cur_w <= txt_max:
        return it
    rem = txt_max
    new_parts = []
    for txt, role in it["parts"]:
        if rem <= 0:
            break
        w = cm.disp_width(txt)
        if w <= rem:
            new_parts.append((txt, role))
            rem -= w
        else:
            new_parts.append((cm.truncate_to_width(txt, rem), role))
            rem = 0
    return {**it, "parts": new_parts, "pad": 0}


def _compact_item(it: dict, lvl: int, L: dict) -> dict:
    cid = it["cap_id"]
    parts = list(it["parts"])
    if cid == "context":
        if lvl >= 2:
            parts = [p for p in parts if p[1] != "acc" or "!" in p[0]]
            parts = [(L["ctx"] if p[1] == "lbl" and p[0] == L["context"] else p[0].rstrip() if p[1] == "val" else p[0], p[1]) for p in parts]
        if lvl >= 3:
            vals = [p for p in parts if p[1] == "val"]
            if vals:
                parts = [(vals[0][0].replace(" ", ""), "val")]
    elif cid == "cache":
        parts = [p for p in parts if not (lvl >= 1 and p[1] == "lbl" and p[0] == L["live_tag"])]
        if lvl >= 2:
            parts = [(L["c"] if p[1] == "lbl" else p[0], p[1]) for p in parts]
            parts = [("!" if p[1] == "acc" and ("cold" in p[0] or "冷却" in p[0] or "3m" in p[0]) else p[0], p[1]) for p in parts]
    elif cid == "speed":
        vals = [p for p in parts if p[1] == "val"]
        if vals:
            v = vals[0][0].replace(" tok/s", "t/s")
            if lvl >= 3:
                parts = [(v.replace("t/s", ""), "val")]
            elif lvl >= 2:
                parts = [(v, "val")]
            else:
                parts = [(L["spd"], "lbl"), (v, "val")]
    elif cid in ("gemini", "claude"):
        short_lbl = ("G " if lvl >= 3 else "Gem ") if cid == "gemini" else ("Cl " if lvl >= 3 else "Cla ")
        out = []
        for idx, (txt, role) in enumerate(parts):
            if idx == 0 and role == "lbl" and lvl >= 2:
                out.append((short_lbl, role))
            elif role == "lbl" and txt.startswith("(↻") and lvl >= 1:
                continue
            elif role == "acc" and ("■" in txt or "□" in txt) and lvl >= 2:
                continue
            elif role == "lbl" and txt == " · Wk:" and lvl >= 2:
                out.append(("·", role))
            elif role == "val":
                t2 = txt[3:] if (lvl >= 2 and txt.startswith("5h:")) else txt
                if lvl >= 3 and "." in t2 and t2.endswith("%"):
                    try:
                        t2 = f"{round(float(t2[:-1]))}%"
                    except ValueError:
                        pass
                out.append((t2, role))
            else:
                out.append((txt, role))
        parts = out
    elif cid == "gcp":
        if lvl >= 3 and parts and parts[0][1] == "lbl":
            parts[0] = ("G ", "lbl")
    elif cid == "gcp_burn":
        if lvl >= 2 and parts and parts[0][1] == "lbl":
            parts[0] = ("" if lvl >= 3 else "Σ ", "lbl")
    elif cid == "sessions":
        if lvl >= 2:
            vals = [p for p in parts if p[1] == "val"]
            if vals:
                parts = [vals[0]]
        elif lvl >= 1 and len(parts) >= 3 and parts[2][0].startswith(" · 1h:"):
            parts = parts[:2]
    return {**it, "parts": parts}


def _expand_col_ws(col_ws: list[int], max_w: int, sep_w: int) -> list[int]:
    if not col_ws:
        return col_ws
    cur_w = sum(col_ws) + (len(col_ws) - 1) * sep_w
    extra = max_w - cur_w
    if extra <= 0:
        return col_ws
    ws = list(col_ws)
    for _ in range(extra):
        mi = ws.index(min(ws))
        ws[mi] += 1
    return ws


def _pack_grid(items: list[dict], cols: int, max_w: int, sep_w: int, style: str, expand_w: bool) -> list[list[dict]] | None:
    if not items or cols <= 0:
        return None
    nrows = (len(items) + cols - 1) // cols
    grows = [items[r * cols : (r + 1) * cols] for r in range(nrows)]
    col_ws = [
        max((_cap_width(grows[r][c], style) if c < len(grows[r]) else 0) for r in range(nrows))
        for c in range(cols)
    ]
    total_w = sum(col_ws) + (cols - 1) * sep_w
    if total_w > max_w:
        return None
    if expand_w:
        col_ws = _expand_col_ws(col_ws, max_w, sep_w)
    out = []
    for gr in grows:
        out.append([{**it, "pad": col_ws[c] - _cap_width(it, style)} for c, it in enumerate(gr)])
    return out


def _pack_flow(items: list[dict], max_w: int, do_wrap: bool, sep_w: int, style: str) -> list[list[dict]]:
    if not items:
        return []
    if not do_wrap or max_w <= 0:
        return [items]
    rows = []
    cur = []
    cur_w = 0
    for it in items:
        iw = _cap_width(it, style)
        if not cur:
            cur = [it]
            cur_w = iw
        elif cur_w + sep_w + iw <= max_w:
            cur.append(it)
            cur_w += sep_w + iw
        else:
            rows.append(cur)
            cur = [it]
            cur_w = iw
    if cur:
        rows.append(cur)
    return rows


def _render_capsule(it: dict, sp: tuple, acc_sp: tuple, pal: dict, style: str, tc: bool, tint: bool) -> str:
    pad_str = " " * int(it.get("pad", 0))
    plain = _item_plain(it)
    if style == "minimal" or not tc:
        c16 = acc_sp[7] if tint else sp[7]
        core = f"{c16}{plain}{RST}" if c16 else plain
        return core + pad_str

    glbl = sp[4]
    vcol = acc_sp[2] if tint else sp[5]
    body = "".join(
        f"\x1b[38;2;{glbl if role == 'lbl' else (acc_sp[2] if role == 'acc' else vcol)}m{txt}"
        for txt, role in it["parts"]
    )
    ipfx = f"\x1b[38;2;{acc_sp[2]}m{it['icon']} " if it.get("icon") else ""

    if style == "outline":
        brd = sp[6]
        return f"\x1b[38;2;{brd}m[ {ipfx}{body}{pad_str}\x1b[38;2;{brd}m ]{RST}"
    if style == "ghost":
        brd = pal.get("ghost_brd", "107;114;128")
        return f"\x1b[38;2;{brd}m[{ipfx}{body}{pad_str}\x1b[38;2;{brd}m]{RST}"
    if style == "capsule":
        gbg = sp[3]
        return f"\x1b[38;2;{gbg}m\ue0b6\x1b[48;2;{gbg}m {ipfx}{body}{pad_str} \x1b[0;38;2;{gbg}m\ue0b4{RST}"
    if style == "powerline":
        return f"\x1b[38;2;{sp[0]}m\ue0b6\x1b[48;2;{sp[0]};38;2;{sp[1]}m {plain}{pad_str} \x1b[0;38;2;{sp[0]}m\ue0b4{RST}"
    return f"\x1b[48;2;{sp[0]};38;2;{sp[2]}m▎\x1b[38;2;{sp[1]}m {plain}{pad_str} {RST}"


def _build_capsules(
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
) -> list[dict]:
    L = LANG_ZH if cfg.get("language") == "zh" else LANG_EN
    ind = str(cfg.get("indicator") or "ring")
    q_prec = str(cfg.get("quota_precision") or "exact")
    sec_metric = str(cfg.get("secondary_metric") or "burn")
    mods = cfg.get("modules") if isinstance(cfg.get("modules"), dict) else {}
    m_ctx = mods.get("context", True) is not False
    m_cache = mods.get("cache", True) is not False
    m_speed = mods.get("speed", True) is not False
    m_quota = mods.get("quota", True) is not False
    m_sess = mods.get("sessions", True) is not False
    wide_rich = eff_cols >= 118
    tight_q = eff_cols < 86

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

    cache_hit, cache_age, live_tps = _read_transcript_tail(
        t_path, now_ts, is_gcp_mode=is_gcp_mode, cache_dir=cache_dir
    )
    if cache_hit is None:
        cur_u = cw_obj.get("current_usage")
        if isinstance(cur_u, dict):
            den = int(cur_u.get("input_tokens") or 0) + int(cur_u.get("cache_read_input_tokens") or 0) + int(cur_u.get("cache_creation_input_tokens") or 0)
            if den > 0:
                cache_hit = (int(cur_u.get("cache_read_input_tokens") or 0) / den) * 100.0

    items = []

    # 1. Context (Single Effective Auto-Compact Ceiling + >200k accent)
    if m_ctx:
        cp = ctx_info["pct"]
        if cp is not None:
            cp_r = int(round(cp))
            ex200 = bool(ctx_info["exceeds_200k"])
            slot = "alert" if (cp_r >= 90 or (ex200 and cp_r >= 75)) else ("warn" if (cp_r >= 75 or ex200) else "ctx")
            icon = "▲" if slot == "alert" else (cm.ring_glyph(cp_r) if ind == "ring" else "")
            parts = [(L["context"] if wide_rich else L["ctx"], "lbl"), (f"{cp_r}%", "val")]
            if ex200 and cp_r < 90:
                parts.append((" !200k", "acc"))
            if ind == "bar" or wide_rich:
                parts.append((f" {cm.bar6_glyph(cp_r)}", "acc"))
            items.append({"cap_id": "context", "icon": icon, "parts": parts, "slot": slot, "tint": slot != "ctx"})
        else:
            items.append({"cap_id": "context", "icon": "◈", "parts": [("Faiz", "val")], "slot": "ctx", "tint": False})

    # 2. Prompt Cache Hit & TTL Cooldown
    if m_cache:
        if cache_hit is not None:
            if cache_age is not None and cache_age >= 240:
                c_slot, c_tag, c_tint = "alert", L["cold"], True
            elif cache_age is not None and cache_age >= 180:
                c_slot, c_tag, c_tint = "warn", " !3m", True
            elif cache_hit < 50:
                c_slot, c_tag, c_tint = "warn", " !", True
            else:
                c_slot, c_tag, c_tint = "ok", "", False
            parts = [(L["cache"], "lbl"), (f"{cache_hit:.1f}%", "val")]
            if c_tag:
                parts.append((c_tag, "acc"))
            elif wide_rich and cache_age is not None:
                parts.append((L["live_tag"], "lbl"))
            icon = "▲" if c_slot == "alert" else (cm.ring_glyph(cache_hit) if ind == "ring" else "●")
            items.append({"cap_id": "cache", "icon": icon, "parts": parts, "slot": c_slot, "tint": c_tint})
        elif ctx_info["pct"] is not None:
            items.append({"cap_id": "cache", "icon": "○", "parts": [(L["cache"], "lbl"), ("--", "lbl")], "slot": "muted", "tint": False})

    # 3. Live Token Speed
    if m_speed:
        if live_tps is not None and live_tps > 0:
            s_slot = "alert" if live_tps < 10 else ("warn" if live_tps < 25 else "ok")
            s_unit = " tok/s" if wide_rich else "t/s"
            items.append({
                "cap_id": "speed",
                "icon": "▲" if s_slot == "alert" else "▸",
                "parts": [(L["speed"], "lbl"), (f"{live_tps}{s_unit}", "val")],
                "slot": s_slot,
                "tint": s_slot != "ok",
            })
        elif ctx_info["pct"] is not None:
            items.append({"cap_id": "speed", "icon": "▸", "parts": [(L["speed"], "lbl"), ("--", "lbl")], "slot": "muted", "tint": False})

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
                g_icon, g_slot, g_tint = "▲", "alert", True
                g_parts = [("GCP ", "lbl"), (f"!ADC · {gcp_procs}p", "acc")]
            elif gcp_tpm >= tpm_a or gcp_rpm >= rpm_a:
                g_icon, g_slot, g_tint = "▲", "alert", True
                g_parts = [("GCP ", "lbl"), (f"{cm.fmt_tokens(gcp_tpm)}·{gcp_rpm}r · {gcp_procs}p", "acc")]
            elif gcp_tpm >= tpm_w or gcp_rpm >= rpm_w:
                g_icon, g_slot, g_tint = "▲", "warn", True
                g_parts = [("GCP ", "lbl"), (f"{cm.fmt_tokens(gcp_tpm)}·{gcp_rpm}r · {gcp_procs}p", "acc")]
            elif gcp_tpm == 0 and gcp_rpm == 0:
                g_icon, g_slot, g_tint = "○", "base", False
                g_parts = [("GCP ", "lbl"), (f"Idle · {gcp_procs}p", "val")]
            else:
                g_icon, g_slot, g_tint = "●", "base", False
                g_parts = [("GCP ", "lbl"), (f"{cm.fmt_tokens(gcp_tpm)}·{gcp_rpm}r · {gcp_procs}p", "val")]
            items.append({"cap_id": "gcp", "icon": g_icon, "parts": g_parts, "slot": g_slot, "tint": g_tint})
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

            if pro5 is not None or prowk is not None:
                g_over = bool(pace5 and pace5["show_eta"])
                g_slot = "alert" if (pro5 is not None and pro5 < 20) else ("warn" if (pro5 is not None and pro5 < 40) or g_over else ("ctx" if active_family == "gemini" else "base"))
                g_icon = "▲" if g_slot == "alert" else (cm.ring_glyph(pro5) if (ind == "ring" and pro5 is not None) else "")
                g_lbl = "Gemini* " if (active_family == "gemini" and wide_rich) else "Gemini "
                g_parts = [(g_lbl, "lbl"), (f"5h:{cm.fmt_quota_pct(pro5, q_prec, tight_q)}%" if pro5 is not None else "5h:--", "val")]
                if wide_rich and rem5_sec and rem5_sec > 0:
                    g_parts.append((f"(↻{cm.fmt_duration(rem5_sec)})", "lbl"))
                if g_over and pace5 and pace5["runs_out_seconds"] is not None:
                    g_parts.append((f" ↑~{cm.fmt_duration(pace5['runs_out_seconds'])}!", "acc"))
                if prowk is not None:
                    g_parts.append((" · Wk:", "lbl"))
                    g_parts.append((f"{cm.fmt_quota_pct(prowk, q_prec, tight_q)}%", "val"))
                items.append({"cap_id": "gemini", "icon": g_icon, "parts": g_parts, "slot": g_slot, "tint": g_slot in ("warn", "alert")})
            else:
                items.append({"cap_id": "gemini", "icon": "○", "parts": [(L["sync"], "lbl")], "slot": "muted", "tint": False})

            if cla5 is not None or cla_wk is not None:
                c_min = min(x for x in (cla5, cla_wk) if x is not None)
                c_over = bool(cla_pace5 and cla_pace5["show_eta"])
                c_slot = "alert" if c_min < 20 else ("warn" if (c_min < 40 or c_over) else ("ctx" if active_family == "3p" else "base"))
                c_icon = "▲" if c_slot == "alert" else (cm.ring_glyph(c_min) if ind == "ring" else "")
                c_lbl = "Claude* " if (active_family == "3p" and wide_rich) else "Claude "
                c_parts = [(c_lbl, "lbl"), (f"5h:{cm.fmt_quota_pct(cla5, q_prec, tight_q)}%" if cla5 is not None else "5h:--", "val")]
                if c_over and cla_pace5 and cla_pace5["runs_out_seconds"] is not None:
                    c_parts.append((f" ↑~{cm.fmt_duration(cla_pace5['runs_out_seconds'])}!", "acc"))
                if cla_wk is not None:
                    c_parts.append((" · Wk:", "lbl"))
                    c_parts.append((f"{cm.fmt_quota_pct(cla_wk, q_prec, tight_q)}%", "val"))
                items.append({"cap_id": "claude", "icon": c_icon, "parts": c_parts, "slot": c_slot, "tint": c_slot in ("warn", "alert")})

    # 5. Session Burn / Secondary Metric
    if m_sess:
        tot_in = cw_obj.get("total_input_tokens")
        tot_out = cw_obj.get("total_output_tokens")
        sess_tok = (int(tot_in or 0) + int(tot_out or 0)) if (tot_in is not None or tot_out is not None) else None
        tok1h = usage.get("tokens_1h")
        if sec_metric == "burn" and (sess_tok is not None or tok1h is not None):
            b_txt = cm.fmt_session_tokens(sess_tok, tight=tight_q) if sess_tok is not None else f"{cm.fmt_tokens(tok1h)}/h"
            b_parts = [(L["session"] if wide_rich else L["burn"], "lbl"), (b_txt, "val")]
            if wide_rich and sess_tok is not None and isinstance(tok1h, int) and tok1h > 0:
                b_parts.append((f" · 1h:{cm.fmt_tokens(tok1h)}", "lbl"))
            items.append({"cap_id": "sessions", "icon": "◆", "parts": b_parts, "slot": "base", "tint": False})
        else:
            pc = usage.get("sub_count")
            gc = usage.get("gcp_count") or 0
            if pc is not None:
                items.append({"cap_id": "sessions", "icon": "·", "parts": [(L["sess"], "lbl"), (f"{pc}·{gc}", "val")], "slot": "base", "tint": False})

    # 6. GCP Channel Burn Capsule (GCP mode only)
    if is_gcp_mode and m_quota:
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
        proj_short = cm.truncate_to_width(proj, 14) if (proj and wide_rich) else "GCPΣ"
        items.append({
            "cap_id": "gcp_burn",
            "icon": "◆",
            "parts": [(f"{proj_short} ", "lbl"), (f"{cm.fmt_tokens(b1h)}/{cm.fmt_tokens(b24h)}", "val")],
            "slot": "base",
            "tint": False,
        })

    # 7. Pure-stdin Agent Approval / Error / Orchestrator Badge (silent when idle!)
    agent_state = str(payload.get("agent_state") or "").lower()
    m_disp = str(model_obj.get("display_name") or model_obj.get("id") or "")
    if "confirm" in agent_state or "approv" in agent_state or "needs" in agent_state:
        items.append({"cap_id": "agent", "icon": "▲", "parts": [(f"! {L['approval']}", "acc")], "slot": "alert", "tint": True})
    elif "error" in agent_state:
        items.append({"cap_id": "agent", "icon": "▲", "parts": [(f"! {L['error']}", "acc")], "slot": "alert", "tint": True})
    elif "orchestrator" in m_disp.lower() and wide_rich:
        short_m = cm.truncate_to_width(m_disp.replace("Orchestrator", "Orch"), 18)
        items.append({"cap_id": "agent", "icon": "◈", "parts": [(short_m, "val")], "slot": "ctx", "tint": False})

    return items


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
    """Pure, deterministic StatusLine renderer (zero network, read-only alerts.d)."""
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
    req_style = str(cfg.get("style") or "outline").lower()
    eff_style = req_style if has_tc else "minimal"
    narrow_cfg = str(cfg.get("narrow_style") or "auto").lower()
    narrow_style = "minimal" if not has_tc else (narrow_cfg if narrow_cfg in ("outline", "capsule") else ("outline" if eff_style in ("capsule", "pill", "powerline") else eff_style))
    color_mode = str(cfg.get("color_mode") or "row").lower()
    row_colors = cfg.get("row_colors") if isinstance(cfg.get("row_colors"), list) and cfg.get("row_colors") else ["blue"]
    cap_cols = cfg.get("capsule_colors") if isinstance(cfg.get("capsule_colors"), dict) else {}
    top_gap = cfg.get("top_gap", True) is not False
    line_gap = cfg.get("line_gap", True) is not False
    auto_wrap = cfg.get("auto_wrap", True) is not False
    L = LANG_ZH if cfg.get("language") == "zh" else LANG_EN

    term_cols = _resolve_term_width(payload, cfg, active_env)
    eff_cols = max(20, term_cols - 2)
    t_path = _resolve_transcript_path(payload, active_env, home)

    items = _build_capsules(
        payload, usage, cfg, active_env,
        now_ts=now, eff_cols=eff_cols, is_gcp_mode=is_gcp_mode,
        cache_dir=c_dir, t_path=t_path,
    )
    if not items:
        return ""

    # Single-pass matrix packing (2xN wide -> 2-col narrow -> 1-col ultra-narrow)
    sep_wide = " | " if eff_style == "minimal" else "  "
    sep_narrow = " | " if narrow_style == "minimal" else ("  " if eff_cols >= 54 else " ")
    grid_mode = "flow"
    rows = None
    render_style = eff_style

    if auto_wrap and len(items) >= 4:
        cols2 = (len(items) + 1) // 2
        if len(items) >= 5 and eff_cols >= cols2 * 20:
            for lvl in (0, 1, 2, 3):
                cand = [_compact_item(it, lvl, L) for it in items] if lvl > 0 else items
                g = _pack_grid(cand, cols2, eff_cols, cm.disp_width(sep_wide), eff_style, True)
                if g is not None:
                    rows, grid_mode, render_style = g, "2x4", eff_style
                    break
        if rows is None:
            m4 = sorted(items, key=lambda x: CAP_4X2_RANK.get(x["cap_id"], 99))
            n_cols = 1 if eff_cols < 28 else 2
            sep_n_w = 0 if n_cols == 1 else cm.disp_width(sep_narrow)
            for lvl in (0, 1, 2, 3):
                cand = [_compact_item(it, lvl, L) for it in m4] if lvl > 0 else m4
                g = _pack_grid(cand, n_cols, eff_cols, sep_n_w, narrow_style, True)
                if g is not None:
                    rows, grid_mode, render_style = g, "4x2", narrow_style
                    break
            if rows is None:
                cand = [_compact_item(it, 3, L) for it in m4]
                cell_b = max(10, (eff_cols - sep_n_w) // n_cols)
                clamped = [_clamp_item(it, cell_b, narrow_style) for it in cand]
                g = _pack_grid(clamped, n_cols, eff_cols, sep_n_w, narrow_style, True)
                if g is not None:
                    rows, grid_mode, render_style = g, "4x2", narrow_style

    if rows is None:
        render_style = narrow_style if eff_cols < 86 else eff_style
        sep_f = " | " if render_style == "minimal" else ("  " if eff_cols >= 54 else " ")
        clamped = [_clamp_item(it, eff_cols, render_style) for it in items]
        rows = _pack_flow(clamped, eff_cols, auto_wrap, cm.disp_width(sep_f), render_style)

    sep = " | " if render_style == "minimal" else (sep_wide if grid_mode == "2x4" else sep_narrow)
    sep_w = cm.disp_width(sep)
    is_matrix = grid_mode in ("2x4", "4x2")

    rendered_rows = []
    for ri, row in enumerate(rows):
        row_tok = str(row_colors[0 if is_matrix else (ri % len(row_colors))]).lower()
        row_slot = ROW_TOKEN_TO_SLOT.get(row_tok, "base") if color_mode == "row" else ""
        segs = []
        for it in row:
            c_tok = str(cap_cols.get(it["cap_id"], "auto")).lower()
            if c_tok != "auto" and c_tok in ROW_TOKEN_TO_SLOT:
                use_slot = ROW_TOKEN_TO_SLOT[c_tok]
            elif color_mode == "semantic" or not row_slot:
                use_slot = it["slot"]
            else:
                use_slot = row_slot
            sp = pal.get(use_slot, pal["base"])
            acc_sp = pal.get(it["slot"], pal["base"])
            segs.append(_render_capsule(it, sp, acc_sp, pal, render_style, has_tc, bool(it.get("tint"))))
        rendered_rows.append(sep.join(segs))

    grid_w = (sum(_cap_width(it, render_style) for it in rows[0]) + (len(rows[0]) - 1) * sep_w) if is_matrix else eff_cols
    grid_w = min(grid_w, eff_cols)
    top_rule = f"\x1b[38;2;54;59;69m{'─' * grid_w}{RST}" if has_tc else ("-" * grid_w)
    mid_rule = f"\x1b[38;2;54;59;69m{'╌' * grid_w}{RST}" if has_tc else ("-" * grid_w)

    if grid_mode == "4x2" and len(rendered_rows) >= 4:
        body = "\n".join(rendered_rows[:2]) + (f"\n{mid_rule}\n" if line_gap else "\n") + "\n".join(rendered_rows[2:])
    elif is_matrix and line_gap and len(rendered_rows) > 1:
        body = f"\n{mid_rule}\n".join(rendered_rows)
    else:
        body = "\n".join(rendered_rows)

    if grid_mode == "2x4" and top_gap:
        out_lines = [top_rule, body]
    else:
        out_lines = [body]

    # Silent-until-triggered alerts.d strip (0 lines when healthy, max 1 line when active)
    if alerts is None:
        alerts_dir = active_env.get("FAIZ_ALERTS_DIR") or os.path.join(c_dir, "alerts.d")
        alerts = read_alerts_dir(alerts_dir, now)
    if alerts:
        parts = []
        used_w = 0
        for a in alerts:
            tag = f"[! {a['msg']}]" if not a["msg"].startswith("!") else f"[{a['msg']}]"
            tw = cm.disp_width(tag)
            add_w = tw + (2 if parts else 0)
            if used_w + add_w > eff_cols:
                if not parts:
                    tag = cm.truncate_to_width(tag, eff_cols)
                    parts.append((a["level"], tag))
                break
            parts.append((a["level"], tag))
            used_w += add_w
        if parts:
            if has_tc:
                a_str = "  ".join(
                    f"\x1b[1;38;2;{'242;139;130' if lv == 'alert' else ('250;204;107' if lv == 'warn' else '138;180;248')}m{t}{RST}"
                    for lv, t in parts
                )
            else:
                a_str = "  ".join(
                    f"\x1b[1;{'31' if lv == 'alert' else ('33' if lv == 'warn' else '36')}m{t}{RST}"
                    for lv, t in parts
                )
            out_lines.append(a_str)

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
