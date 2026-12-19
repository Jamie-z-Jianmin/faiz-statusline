"""Zero-heavy-dependency math, time, width, quota pace, and context SSOT for faiz-statusline.

Sunset When: Antigravity CLI (`agy`) natively renders inline quota pace/ETA, effective
auto-compact context budget, GCP ADC 60s rate isolation, and responsive split-pane matrices.

IMPORT FIREWALL: Only stdlib whitelist (sys, os, time, select, json, unicodedata, errno)
may be imported here. Never import dataclasses, typing, pathlib, datetime, sqlite3, or subprocess.
"""

from __future__ import annotations

import os
import unicodedata

WINDOW_5H_SECONDS = 5 * 3600
WINDOW_WEEKLY_SECONDS = 7 * 86400
MIN_FORECAST_ELAPSED_SEC = 600
MIN_CONTEXT_TOKENS = 1024
MAX_CONTEXT_TOKENS = 100_000_000
BUDGET_PCT_TOLERANCE = 1e-6
BUDGET_WINDOW_SHARE = 0.99

# Fallback server auto-compact ceilings when payload omits inferred budget.
# Sunset When: agy stdin natively exposes context_window.compact_threshold.
MODEL_COMPACT_BUDGETS = {
    "gemini 4 neon": 512_000,
    "gemini-4-neon": 512_000,
    "gemini 4 hydrogen": 512_000,
    "gemini-4-hydrogen": 512_000,
    "gemini 4 carbon": 512_000,
    "gemini-4-carbon": 512_000,
    "gemini helium": 512_000,
    "gemini-helium": 512_000,
    "claude sonnet 5.5": 200_000,
    "claude-sonnet-5.5": 200_000,
    "claude opus 5.5": 200_000,
    "claude-opus-5.5": 200_000,
}

_GEMINI_WORDS = frozenset(("gemini", "helium", "hydrogen", "neon", "carbon", "orchestrator"))
_3P_WORDS = frozenset(("claude", "anthropic", "opus", "sonnet", "haiku", "gpt"))


def disp_width(text: str) -> int:
    """Compute terminal column width (ASCII fast-path, East Asian CJK = 2)."""
    if not text:
        return 0
    if text.isascii():
        return len(text)
    total = 0
    eaw = unicodedata.east_asian_width
    for ch in text:
        if unicodedata.combining(ch):
            continue
        w = eaw(ch)
        total += 2 if (w == "W" or w == "F") else 1
    return total


def truncate_to_width(text: str, max_w: int, ellipsis: str = "…") -> str:
    """Truncate string cleanly to at most max_w terminal columns."""
    if max_w <= 0:
        return ""
    if disp_width(text) <= max_w:
        return text
    ew = disp_width(ellipsis)
    if max_w <= ew:
        return ellipsis[:max_w]
    budget = max_w - ew
    out = []
    cur = 0
    eaw = unicodedata.east_asian_width
    for ch in text:
        if unicodedata.combining(ch):
            out.append(ch)
            continue
        cw = 1 if ch.isascii() else (2 if eaw(ch) in ("W", "F") else 1)
        if cur + cw > budget:
            break
        out.append(ch)
        cur += cw
    return "".join(out) + ellipsis


def _days_from_civil(year: int, month: int, day: int) -> int:
    """Howard Hinnant's O(1) days since 1970-01-01 without importing datetime."""
    y = year - (1 if month <= 2 else 0)
    era = (y if y >= 0 else y - 399) // 400
    yoe = y - era * 400
    m_adj = month + (9 if month <= 2 else -3)
    doy = (153 * m_adj + 2) // 5 + day - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def parse_iso_epoch(ts_str: str | None) -> int | None:
    """Parse RFC3339/ISO-8601 timestamp (including Go 9-digit ns and ±HH:MM) to UTC epoch seconds."""
    if not isinstance(ts_str, str):
        return None
    s = ts_str.strip()
    if len(s) < 19 or s[4] != "-" or s[7] != "-" or s[10] not in ("T", "t", " "):
        return None
    try:
        year = int(s[0:4])
        month = int(s[5:7])
        day = int(s[8:10])
        hh = int(s[11:13])
        mm = int(s[14:16])
        ss = int(s[17:19])
    except ValueError:
        return None
    if not (1970 <= year <= 2200 and 1 <= month <= 12 and 1 <= day <= 31):
        return None
    if not (0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 60):
        return None

    idx = 19
    n = len(s)
    if idx < n and s[idx] == ".":
        idx += 1
        while idx < n and "0" <= s[idx] <= "9":
            idx += 1

    tz_offset = 0
    if idx < n:
        tz = s[idx:]
        if tz in ("Z", "z"):
            tz_offset = 0
        elif len(tz) >= 6 and tz[0] in ("+", "-") and tz[3] == ":":
            try:
                th = int(tz[1:3])
                tm = int(tz[4:6])
                tz_offset = (th * 3600 + tm * 60) * (1 if tz[0] == "+" else -1)
            except ValueError:
                return None
        elif len(tz) >= 5 and tz[0] in ("+", "-"):
            try:
                th = int(tz[1:3])
                tm = int(tz[3:5])
                tz_offset = (th * 3600 + tm * 60) * (1 if tz[0] == "+" else -1)
            except ValueError:
                return None
        else:
            return None

    days = _days_from_civil(year, month, day)
    return days * 86400 + hh * 3600 + mm * 60 + min(ss, 59) - tz_offset


def parse_refresh_seconds(refresh_text: str | None) -> int | None:
    """Parse strings like 'Refreshes in 3h 32m' or '45m' to remaining seconds without regex."""
    if not isinstance(refresh_text, str):
        return None
    text = refresh_text.strip()
    if not text:
        return None
    low = text.lower()
    if "available" in low:
        return None
    if "<1m" in low:
        return 30
    pos_in = low.rfind(" in ")
    tail = low[pos_in + 4 :] if pos_in != -1 else low
    hours = 0
    mins = 0
    days = 0
    found = False
    num_buf = []
    for ch in tail:
        if "0" <= ch <= "9":
            num_buf.append(ch)
        elif ch in ("d", "h", "m") and num_buf:
            val = int("".join(num_buf))
            num_buf.clear()
            if ch == "d":
                days = val
            elif ch == "h":
                hours = val
            else:
                mins = val
            found = True
        elif ch not in (" ", "\t"):
            num_buf.clear()
    if not found:
        return None
    return days * 86400 + hours * 3600 + mins * 60


def fmt_tokens(val: int | float | None, *, tight: bool = False) -> str:
    if val is None:
        return "0"
    n = int(val)
    if n >= 1_000_000_000:
        return f"{n / 1_000_000_000:.1f}B"
    if n >= 10_000_000 and tight:
        return f"{round(n / 1_000_000)}M"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{round(n / 1_000)}K"
    return str(n)


def fmt_session_tokens(val: int | float | None, *, tight: bool = False) -> str:
    if val is None:
        return "0"
    n = int(val)
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M" if tight else f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def fmt_duration(seconds: int | float | None) -> str:
    if seconds is None:
        return "--"
    total = max(0, int(seconds))
    if total >= 86400:
        d = total // 86400
        h = (total % 86400) // 3600
        return f"{d}d{h}h"
    h = total // 3600
    m = (total % 3600) // 60
    if h > 0:
        return f"{h}h{m:02d}m"
    return f"{m}m"


def fmt_ttl_countdown(cache_age: int | None, *, window_sec: int = 300, tight: bool = False) -> str:
    """Format remaining 5-minute prompt-cache TTL countdown (e.g. '4m42s' or '4m42')."""
    if cache_age is None:
        return ""
    rem = max(0, int(window_sec) - max(0, int(cache_age)))
    m = rem // 60
    s = rem % 60
    if m > 0:
        return f"{m}m{s:02d}" if tight else f"{m}m{s:02d}s"
    return f"{s}s"


def fmt_quota_pct(val: float, precision: str = "exact", tight: bool = False) -> str:
    if precision == "int" or tight:
        return str(int(round(val)))
    if precision == "1dp":
        return f"{val:.1f}"
    return f"{val:.2f}"


def ring_glyph(pct: float) -> str:
    if pct >= 88:
        return "●"
    if pct >= 63:
        return "◕"
    if pct >= 38:
        return "◑"
    if pct >= 13:
        return "◔"
    return "○"


def bar6_glyph(pct: float) -> str:
    filled = int(round(pct / 16.6667))
    if filled < 0:
        filled = 0
    elif filled > 6:
        filled = 6
    return ("■" * filled) + ("□" * (6 - filled))


def _clean_model_base(raw: str | None) -> str:
    if not isinstance(raw, str):
        return ""
    s = raw[:120].strip().lower()
    if "(" in s and s.endswith(")"):
        s = s[: s.rfind("(")].strip()
    return " ".join(s.split())


def resolve_quota_family(model_obj: object) -> str | None:
    """Resolve which quota pool ('gemini' or '3p') the active model draws on."""
    if not isinstance(model_obj, dict):
        return None
    fields = (model_obj.get("id"), model_obj.get("display_name"))
    found = set()
    for raw in fields:
        base = _clean_model_base(raw)
        if not base:
            continue
        if "orchestrator" in base:
            return "gemini"
        tok = []
        words = []
        for ch in base:
            if ("a" <= ch <= "z") or ("0" <= ch <= "9"):
                tok.append(ch)
            elif tok:
                words.append("".join(tok))
                tok.clear()
        if tok:
            words.append("".join(tok))
        for w in words:
            if w in _GEMINI_WORDS:
                found.add("gemini")
            elif w in _3P_WORDS:
                found.add("3p")
    if len(found) == 1:
        return next(iter(found))
    return None


def compute_quota_pace(
    remaining_pct: float | None,
    reset_seconds: int | None,
    window_seconds: int,
) -> dict[str, object] | None:
    """Compute burn pace vs elapsed window timeline and silent-when-healthy run-out ETA."""
    if (
        remaining_pct is None
        or reset_seconds is None
        or window_seconds <= 0
        or reset_seconds < 0
        or reset_seconds > window_seconds
    ):
        return None
    rem = max(0.0, min(100.0, float(remaining_pct)))
    used_pct = 100.0 - rem
    elapsed_sec = window_seconds - int(reset_seconds)
    elapsed_pct = (elapsed_sec / window_seconds) * 100.0
    pace_delta_pct = int(round(used_pct - elapsed_pct))
    burn_rate = (used_pct / elapsed_pct) if elapsed_pct > 0.01 else 0.0

    if pace_delta_pct >= 5:
        status = "over"
    elif pace_delta_pct <= -5:
        status = "under"
    else:
        status = "on_pace"

    runs_out_seconds: int | None = None
    if elapsed_sec >= MIN_FORECAST_ELAPSED_SEC and 0.0 < rem < 100.0 and used_pct > elapsed_pct:
        est = int((rem * elapsed_sec) / used_pct)
        if 0 < est < reset_seconds:
            runs_out_seconds = est

    # Silent-when-healthy rule: only surface ETA badge when burning >1.05x AND runs out before reset
    show_eta = bool(
        runs_out_seconds is not None
        and (burn_rate > 1.05 or rem < 20.0)
    )
    return {
        "elapsed_pct": round(elapsed_pct, 1),
        "used_pct": round(used_pct, 1),
        "pace_delta_pct": pace_delta_pct,
        "burn_rate": round(burn_rate, 2),
        "status": status,
        "runs_out_seconds": runs_out_seconds,
        "show_eta": show_eta,
    }


def _valid_tok_limit(val: object) -> bool:
    return (
        isinstance(val, int)
        and not isinstance(val, bool)
        and MIN_CONTEXT_TOKENS <= val <= MAX_CONTEXT_TOKENS
    )


def resolve_effective_context(
    cw_obj: object,
    model_obj: object = None,
    *,
    exceeds_200k: bool = False,
    compaction_limit: int = 0,
) -> dict[str, object]:
    """Resolve a single effective context percentage against the active auto-compact ceiling."""
    if not isinstance(cw_obj, dict):
        return {
            "pct": None,
            "used_tokens": None,
            "effective_max": None,
            "source": "none",
            "exceeds_200k": bool(exceeds_200k),
        }

    raw_pct = cw_obj.get("used_percentage")
    used_pct = float(raw_pct) if isinstance(raw_pct, (int, float)) and not isinstance(raw_pct, bool) else None
    raw_win = cw_obj.get("context_window_size")
    win_size = int(raw_win) if _valid_tok_limit(raw_win) else None

    raw_in = cw_obj.get("total_input_tokens")
    in_tok = int(raw_in) if isinstance(raw_in, int) and not isinstance(raw_in, bool) and raw_in >= 0 else None

    # 1. Infer server auto-compact budget if agy computed used_percentage against a lower budget
    inferred_budget = None
    if win_size and in_tok and in_tok > 0 and used_pct and 0.0 < used_pct <= 100.0:
        cand = int(round((in_tok * 100.0) / used_pct))
        if _valid_tok_limit(cand) and cand < win_size * BUDGET_WINDOW_SHARE:
            if abs((in_tok * 100.0) / cand - used_pct) <= BUDGET_PCT_TOLERANCE:
                inferred_budget = cand

    # 2. Optional model table fallback when payload omits used_percentage
    model_budget = None
    if isinstance(model_obj, dict):
        for raw_name in (model_obj.get("id"), model_obj.get("display_name")):
            key = _clean_model_base(raw_name)
            if key in MODEL_COMPACT_BUDGETS:
                model_budget = MODEL_COMPACT_BUDGETS[key]
                break

    # 3. Optional explicit user soft compaction_limit below upper ceiling
    upper = inferred_budget or win_size or model_budget
    if _valid_tok_limit(compaction_limit) and (upper is None or compaction_limit < upper):
        if in_tok is not None:
            est_pct = max(0.0, min(100.0, (in_tok * 100.0) / compaction_limit))
            return {
                "pct": est_pct,
                "used_tokens": in_tok,
                "effective_max": compaction_limit,
                "source": "user_ceiling",
                "exceeds_200k": bool(exceeds_200k or in_tok >= 200_000),
            }

    if used_pct is not None:
        eff_max = inferred_budget or win_size or model_budget
        return {
            "pct": max(0.0, min(100.0, used_pct)),
            "used_tokens": in_tok,
            "effective_max": eff_max,
            "source": "inferred_budget" if inferred_budget else "payload",
            "exceeds_200k": bool(exceeds_200k or (in_tok is not None and in_tok >= 200_000)),
        }

    if in_tok is not None and (model_budget or win_size):
        denom = model_budget or win_size
        return {
            "pct": max(0.0, min(100.0, (in_tok * 100.0) / denom)),
            "used_tokens": in_tok,
            "effective_max": denom,
            "source": "fallback",
            "exceeds_200k": bool(exceeds_200k or in_tok >= 200_000),
        }

    return {
        "pct": None,
        "used_tokens": in_tok,
        "effective_max": upper,
        "source": "none",
        "exceeds_200k": bool(exceeds_200k),
    }


def aggregate_gcp_60s(gcp_win_dir: str, now_ts: int) -> tuple[int, int, int]:
    """Aggregate 60-second GCP TPM, RPM, and active session count from gcp_win/*.tsv."""
    if not gcp_win_dir or not os.path.isdir(gcp_win_dir):
        return (0, 0, 0)
    cut = now_ts - 60
    ceil = now_ts + 10
    tpm = 0
    rpm = 0
    active_cids = 0
    try:
        entries = list(os.scandir(gcp_win_dir))
    except OSError:
        return (0, 0, 0)
    for ent in entries:
        name = ent.name
        if not name.endswith(".tsv") or name.startswith("."):
            continue
        cid_hit = False
        try:
            with open(ent.path, "r", encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    if not line or line[0] == "#":
                        continue
                    parts = line.rstrip("\n").split("\t")
                    if len(parts) < 3:
                        continue
                    try:
                        ts = int(parts[1])
                        tok = int(parts[2])
                    except ValueError:
                        continue
                    if cut <= ts <= ceil:
                        tpm += tok
                        rpm += 1
                        cid_hit = True
        except OSError:
            continue
        if cid_hit:
            active_cids += 1
    return (tpm, rpm, active_cids)
