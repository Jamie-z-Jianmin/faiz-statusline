"""Zero-dependency full telemetry dashboard (`faiz-statusline board` / `status` / `inspect`).

# Sunset When: Antigravity CLI (`agy`) natively ships an interactive full-telemetry usage board.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import sys
import time
from typing import Any, Mapping, Optional

from . import _core_math as cm
from .config import load_config, normalize_config
from .render import ALERTS_MAX_BYTES, ALERTS_MAX_FILES, RST, THEMES, _detect_truecolor
from .store import DEFAULT_CACHE_DIR, compute_gcp_gate, compute_quota_gate, redact_secrets, sanitize_for_json

SCHEMA_VERSION = 1
MIN_WIDTH = 48
MAX_WIDTH = 140
DEFAULT_MAX_WIDTH = 88
STALE_THRESHOLD_SEC = 300
MAX_SNAPSHOT_BYTES = 524_288

# All non-ASCII glyphs here are verified unicodedata.east_asian_width(ch) == "N" (1-cell in CJK locales).
_GLYPHS_UNI = {
    "gemini": "✦",
    "claude": "✻",
    "gcp": "☁",
    "alert": "⚑",
    "sep": "∙",
    "reset": "↻",
    "bar_full": "▰",
    "bar_empty": "▱",
}
_GLYPHS_ASCII = {
    "gemini": "G",
    "claude": "C",
    "gcp": "@",
    "alert": "!",
    "sep": "|",
    "reset": "R",
    "bar_full": "=",
    "bar_empty": "-",
}

_LABELS_EN = {
    "title": "Faiz StatusLine Board",
    "sub_channel": "Subscription",
    "gcp_channel": "GCP ADC",
    "updated": "updated",
    "ago": "ago",
    "stale": "[STALE]",
    "no_snapshot": "[NO SNAPSHOT]",
    "refresh_failed": "[REFRESH FAILED: cached]",
    "sec_quotas": "Quota Pools & Pace",
    "sec_gcp": "GCP ADC Rate & Quotas",
    "sec_burn": "Token Burn & Cache",
    "sec_alerts": "Active Alerts",
    "no_quota": "No quota snapshot yet (run: faiz-statusline board -r)",
    "no_models": "No 24h model burn recorded",
    "full": "full",
    "idle": "idle",
    "cache_hit": "Cache Hit",
    "cache_short": "Cache",
    "sessions": "Sessions",
    "channels": "Channels",
    "sub_short": "Sub",
    "gcp_short": "GCP",
    "others": "others",
    "active": "Active",
    "gate": "Gate",
    "warn": "warn",
    "gcp_burn": "GCP Burn",
    "more_alerts": "more alerts",
    "ttl": "ttl",
    "late": "late",
}

_LABELS_ZH = {
    "title": "Faiz 状态栏数据看板",
    "sub_channel": "订阅通道",
    "gcp_channel": "GCP ADC",
    "updated": "更新于",
    "ago": "前",
    "stale": "[已过期]",
    "no_snapshot": "[无快照]",
    "refresh_failed": "[刷新失败:已降级缓存]",
    "sec_quotas": "配额池与消耗速率",
    "sec_gcp": "GCP ADC 速率与配额",
    "sec_burn": "Token 消耗与缓存",
    "sec_alerts": "活动告警",
    "no_quota": "暂无配额快照 (运行: faiz-statusline board -r)",
    "no_models": "近24h暂无模型消耗记录",
    "full": "满额",
    "idle": "空闲",
    "cache_hit": "缓存命中",
    "cache_short": "缓存",
    "sessions": "会话",
    "channels": "通道拆分",
    "sub_short": "订阅",
    "gcp_short": "GCP",
    "others": "其他",
    "active": "活跃进程",
    "gate": "门禁",
    "warn": "告警线",
    "gcp_burn": "GCP 消耗",
    "more_alerts": "条告警",
    "ttl": "剩余",
    "late": "超时",
}


def clamp_width(width: int) -> int:
    return max(MIN_WIDTH, min(int(width), MAX_WIDTH))


def default_board_width(env: Optional[Mapping[str, str]] = None) -> int:
    active_env = env if env is not None else os.environ
    col_env = active_env.get("COLUMNS", "")
    if col_env.isdigit() and int(col_env) > 0:
        cols = int(col_env)
    else:
        try:
            cols = shutil.get_terminal_size((DEFAULT_MAX_WIDTH, 24)).columns
        except OSError:
            cols = DEFAULT_MAX_WIDTH
    return max(MIN_WIDTH, min(cols, DEFAULT_MAX_WIDTH))


def resolve_use_color(
    env: Optional[Mapping[str, str]] = None,
    *,
    no_color_flag: bool = False,
    is_tty: Optional[bool] = None,
) -> bool:
    if no_color_flag:
        return False
    active_env = env if env is not None else os.environ
    if active_env.get("NO_COLOR"):
        return False
    if active_env.get("FORCE_COLOR") == "1":
        return True
    tty = sys.stdout.isatty() if is_tty is None else bool(is_tty)
    return tty


def _env_int(env: Mapping[str, str], key: str, default: int) -> int:
    raw = env.get(key)
    if raw is not None and str(raw).strip().isdigit():
        val = int(str(raw).strip())
        if val > 0:
            return val
    return default


def _read_json_dict(path: Path, max_bytes: int = MAX_SNAPSHOT_BYTES) -> dict[str, Any]:
    try:
        st = path.stat()
        if st.st_size <= 0 or st.st_size > max_bytes:
            return {}
        obj = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        return obj if isinstance(obj, dict) else {}
    except (OSError, ValueError):
        return {}


def _file_mtime(path: Path) -> int:
    try:
        return int(path.stat().st_mtime)
    except OSError:
        return 0


def read_board_alerts(alerts_dir: Path | str, now_ts: int) -> list[dict[str, Any]]:
    """100% read-only alerts.d/*.json + _watchdog.json reader (preserves full raw msg, source, TTL)."""
    if not alerts_dir:
        return []
    base = Path(alerts_dir)
    try:
        if not base.is_dir():
            return []
        entries = list(os.scandir(base))
    except OSError:
        return []

    alerts: list[dict[str, Any]] = []

    wd_path = base / "_watchdog.json"
    if wd_path.is_file():
        wd = _read_json_dict(wd_path, max_bytes=ALERTS_MAX_BYTES)
        exp_by = wd.get("expect_by")
        if isinstance(exp_by, (int, float)) and not isinstance(exp_by, bool) and now_ts > int(exp_by):
            lbl = str(wd.get("label") or "OPS")[:12].strip() or "OPS"
            late_sec = max(0, now_ts - int(exp_by))
            alerts.append({
                "level": "alert",
                "source": "watchdog",
                "msg": f"! {lbl} WATCHDOG STALE",
                "expires_at": int(exp_by),
                "ttl_seconds": 0,
                "late_seconds": late_sec,
                "priority": 0,
            })

    scanned = 0
    for ent in entries:
        if scanned >= ALERTS_MAX_FILES:
            break
        name = ent.name
        if name.startswith(".") or name.startswith("_") or name.endswith(".tmp") or not name.endswith(".json"):
            continue
        scanned += 1
        data = _read_json_dict(Path(ent.path), max_bytes=ALERTS_MAX_BYTES)
        if not data:
            continue
        exp = data.get("expires_at")
        if not isinstance(exp, (int, float)) or isinstance(exp, bool) or int(exp) <= now_ts:
            continue
        raw_msg = str(data.get("msg") or "").replace("\n", " ").replace("\r", " ").strip()
        if not raw_msg:
            continue
        msg = redact_secrets(raw_msg)
        lvl = str(data.get("level") or "warn").strip().lower()
        if lvl not in ("alert", "warn", "info"):
            lvl = "warn"
        src = str(data.get("source") or Path(name).stem).replace("\n", " ").strip()
        prio = 1 if lvl == "alert" else (2 if lvl == "warn" else 3)
        exp_int = int(exp)
        alerts.append({
            "level": lvl,
            "source": src,
            "msg": msg,
            "expires_at": exp_int,
            "ttl_seconds": max(0, exp_int - now_ts),
            "priority": prio,
        })

    alerts.sort(key=lambda a: (a["priority"], str(a.get("source", "")), str(a.get("msg", ""))))
    return alerts


def _fmt_age(seconds: int, *, lang: str = "en") -> str:
    s = max(0, int(seconds))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m"
    h = s // 3600
    m = (s % 3600) // 60
    return f"{h}h{m:02d}m" if m > 0 else f"{h}h"


def _fmt_ttl(seconds: int) -> str:
    s = max(0, int(seconds))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        m = s // 60
        rem = s % 60
        return f"{m}m{rem:02d}s" if rem > 0 else f"{m}m"
    return cm.fmt_duration(s)


def _infer_preset(cfg: dict[str, Any]) -> str:
    style = str(cfg.get("style") or "")
    line_gap = str(cfg.get("line_gap") or "")
    if style == "pill_flat" and line_gap == "blank":
        return "pills"
    if style == "stream" and line_gap == "none":
        return "stream"
    return "custom"


def _extract_pool(
    *,
    key: str,
    family: str,
    window: str,
    window_seconds: int,
    pct: Optional[float],
    refresh_text: str,
    reset_at_epoch: Optional[int],
    fetched_epoch: int,
    now_ts: int,
) -> dict[str, Any]:
    clean_pct: Optional[float] = None
    if isinstance(pct, (int, float)) and not isinstance(pct, bool):
        clean_pct = round(max(0.0, min(100.0, float(pct))), 2)

    ref_low = refresh_text.lower()
    is_full = ("available" in ref_low) or (clean_pct is not None and clean_pct >= 100.0 and not reset_at_epoch)

    resolved_reset_at: Optional[int] = None
    reset_sec: Optional[int] = None

    if isinstance(reset_at_epoch, (int, float)) and not isinstance(reset_at_epoch, bool) and int(reset_at_epoch) > 0:
        resolved_reset_at = int(reset_at_epoch)
        reset_sec = max(0, resolved_reset_at - now_ts)
    elif not is_full and refresh_text:
        parsed = cm.parse_refresh_seconds(refresh_text)
        if parsed is not None:
            if fetched_epoch > 0:
                resolved_reset_at = fetched_epoch + parsed
                reset_sec = max(0, resolved_reset_at - now_ts)
            else:
                reset_sec = max(0, parsed)

    pace = cm.compute_quota_pace(clean_pct, reset_sec, window_seconds)
    eta_seconds: Optional[int] = None
    if pace is not None and pace.get("show_eta") and isinstance(pace.get("runs_out_seconds"), int):
        eta_seconds = int(pace["runs_out_seconds"])

    return {
        "key": key,
        "family": family,
        "window": window,
        "remaining_pct": clean_pct,
        "reset_seconds": reset_sec,
        "reset_at_epoch": resolved_reset_at,
        "refresh_text": refresh_text,
        "is_full": bool(is_full and reset_sec is None),
        "pace": pace,
        "eta_seconds": eta_seconds,
    }


def build_board_data(
    *,
    usage: Optional[Mapping[str, Any]] = None,
    cfg: Optional[Mapping[str, Any]] = None,
    alerts: Optional[list[dict[str, Any]]] = None,
    env: Optional[Mapping[str, str]] = None,
    now_ts: Optional[int] = None,
    snapshot_mtime: int = 0,
    refresh_error: Optional[str] = None,
) -> dict[str, Any]:
    """Assemble structured telemetry dictionary for both terminal rendering and `--json`."""
    active_env = env if env is not None else os.environ
    ts = int(time.time()) if now_ts is None else int(now_ts)
    norm_cfg = normalize_config(dict(cfg)) if cfg is not None else normalize_config({})
    snap: dict[str, Any] = dict(usage) if isinstance(usage, Mapping) else {}
    active_alerts = list(alerts) if alerts is not None else []

    has_snapshot = bool(snap)
    fetched_ep = int(snap.get("fetched_epoch") or snap.get("pty_fetched_epoch") or 0)
    if fetched_ep <= 0 and snap.get("fetched_at"):
        parsed_ep = cm.parse_iso_epoch(str(snap.get("fetched_at")))
        if parsed_ep:
            fetched_ep = parsed_ep
    if fetched_ep <= 0 and has_snapshot and snapshot_mtime > 0:
        fetched_ep = int(snapshot_mtime)

    age_seconds: Optional[int] = max(0, ts - fetched_ep) if (has_snapshot and fetched_ep > 0) else None
    is_stale = bool(snap.get("stale", False)) or (age_seconds is not None and age_seconds > STALE_THRESHOLD_SEC)

    eff_refresh_err = refresh_error
    if not eff_refresh_err and snap.get("error"):
        eff_refresh_err = str(snap.get("error"))[:140]

    # Parse quota buckets
    buckets = snap.get("buckets") if isinstance(snap.get("buckets"), list) else []
    gem_bucket: dict[str, Any] = {}
    cla_bucket: dict[str, Any] = {}
    for b in buckets:
        if not isinstance(b, dict):
            continue
        up = str(b.get("group_name") or "").upper()
        if "GEMINI" in up and not gem_bucket:
            gem_bucket = b
        elif ("CLAUDE" in up or "3P" in up) and not cla_bucket:
            cla_bucket = b

    gem_5h_pct = gem_bucket.get("five_hour_pct") if gem_bucket.get("five_hour_pct") is not None else snap.get("sub_5h_pct")
    gem_wk_pct = gem_bucket.get("weekly_pct") if gem_bucket.get("weekly_pct") is not None else snap.get("sub_wk_pct")
    cla_5h_pct = cla_bucket.get("five_hour_pct") if cla_bucket.get("five_hour_pct") is not None else snap.get("claude_5h_pct")
    cla_wk_pct = cla_bucket.get("weekly_pct") if cla_bucket.get("weekly_pct") is not None else snap.get("claude_wk_pct")

    gem_5h_ref = str(gem_bucket.get("five_hour_refresh") or snap.get("sub_5h_refresh_text") or "")
    gem_wk_ref = str(gem_bucket.get("weekly_refresh") or "")
    cla_5h_ref = str(cla_bucket.get("five_hour_refresh") or "")
    cla_wk_ref = str(cla_bucket.get("weekly_refresh") or "")

    quotas = {
        "gemini_5h": _extract_pool(
            key="gemini_5h",
            family="gemini",
            window="5h",
            window_seconds=cm.WINDOW_5H_SECONDS,
            pct=gem_5h_pct,
            refresh_text=gem_5h_ref,
            reset_at_epoch=snap.get("sub_5h_reset_at_epoch"),
            fetched_epoch=fetched_ep,
            now_ts=ts,
        ),
        "gemini_weekly": _extract_pool(
            key="gemini_weekly",
            family="gemini",
            window="weekly",
            window_seconds=cm.WINDOW_WEEKLY_SECONDS,
            pct=gem_wk_pct,
            refresh_text=gem_wk_ref,
            reset_at_epoch=snap.get("sub_wk_reset_at_epoch"),
            fetched_epoch=fetched_ep,
            now_ts=ts,
        ),
        "claude_5h": _extract_pool(
            key="claude_5h",
            family="claude",
            window="5h",
            window_seconds=cm.WINDOW_5H_SECONDS,
            pct=cla_5h_pct,
            refresh_text=cla_5h_ref,
            reset_at_epoch=snap.get("claude_5h_reset_at_epoch"),
            fetched_epoch=fetched_ep,
            now_ts=ts,
        ),
        "claude_weekly": _extract_pool(
            key="claude_weekly",
            family="claude",
            window="weekly",
            window_seconds=cm.WINDOW_WEEKLY_SECONDS,
            pct=cla_wk_pct,
            refresh_text=cla_wk_ref,
            reset_at_epoch=snap.get("claude_wk_reset_at_epoch"),
            fetched_epoch=fetched_ep,
            now_ts=ts,
        ),
    }

    has_sub_quotas = any(q["remaining_pct"] is not None for q in quotas.values())
    quota_gate = str(snap.get("quota_gate") or compute_quota_gate(buckets))

    # Parse burn & channels
    burn_raw = snap.get("burn") if isinstance(snap.get("burn"), dict) else {}
    tokens_1h = int(burn_raw.get("tokens_1h") if burn_raw.get("tokens_1h") is not None else (snap.get("tokens_1h") or 0))
    tokens_24h = int(burn_raw.get("tokens_24h") if burn_raw.get("tokens_24h") is not None else (snap.get("tokens_24h") or 0))
    cache_hit_rate = float(
        burn_raw.get("cache_hit_rate") if burn_raw.get("cache_hit_rate") is not None else (snap.get("cache_hit_rate") or 0.0)
    )
    active_sessions = int(burn_raw.get("active_sessions") or 0)

    raw_models = burn_raw.get("by_model_24h") if isinstance(burn_raw.get("by_model_24h"), dict) else {}
    sorted_model_pairs = sorted(
        ((str(k), int(v)) for k, v in raw_models.items() if isinstance(v, (int, float)) and not isinstance(v, bool) and int(v) > 0),
        key=lambda kv: (-kv[1], kv[0]),
    )
    by_model_24h = {k: v for k, v in sorted_model_pairs}
    model_total = sum(v for _, v in sorted_model_pairs)
    denom = model_total if model_total > 0 else max(1, tokens_24h)

    top_models: list[dict[str, Any]] = []
    for name, tok in sorted_model_pairs[:5]:
        top_models.append({
            "model": name,
            "tokens": tok,
            "share": round(tok / denom, 4),
            "is_others": False,
        })
    if len(sorted_model_pairs) > 5:
        rem_items = sorted_model_pairs[5:]
        rem_tok = sum(v for _, v in rem_items)
        top_models.append({
            "model": "others",
            "count": len(rem_items),
            "tokens": rem_tok,
            "share": round(rem_tok / denom, 4),
            "is_others": True,
        })

    raw_by_ch = burn_raw.get("by_channel") if isinstance(burn_raw.get("by_channel"), dict) else {}
    by_channel: dict[str, dict[str, Any]] = {}
    for ck in ("sub", "gcp"):
        cv = raw_by_ch.get(ck) if isinstance(raw_by_ch.get(ck), dict) else {}
        by_channel[ck] = {
            "tokens_1h": int(cv.get("tokens_1h") or 0),
            "tokens_24h": int(cv.get("tokens_24h") or 0),
            "cache_hit_rate": float(cv.get("cache_hit_rate") or 0.0),
            "active_sessions": int(cv.get("active_sessions") or 0),
        }

    sub_has_burn = (by_channel["sub"]["tokens_1h"] > 0) or (by_channel["sub"]["tokens_24h"] > 0)
    gcp_has_burn = (by_channel["gcp"]["tokens_1h"] > 0) or (by_channel["gcp"]["tokens_24h"] > 0)
    show_channel_split = bool(sub_has_burn and gcp_has_burn)

    # Parse GCP & channel mode
    ch_raw = snap.get("channels") if isinstance(snap.get("channels"), dict) else {}
    sub_count = int(ch_raw.get("sub_count") if ch_raw.get("sub_count") is not None else (snap.get("sub_count") or 0))
    gcp_count = int(ch_raw.get("gcp_count") if ch_raw.get("gcp_count") is not None else (snap.get("gcp_count") or 0))
    auth_method = str(ch_raw.get("active_auth_method") or ("adc" if active_env.get("AGY_ADC_AUTH") == "1" else "consumer"))

    gcp_tpm_60 = int(burn_raw.get("gcp_tpm_60") if burn_raw.get("gcp_tpm_60") is not None else (snap.get("gcp_tpm_60") or 0))
    gcp_rpm_60 = int(burn_raw.get("gcp_rpm_60") if burn_raw.get("gcp_rpm_60") is not None else (snap.get("gcp_rpm_60") or 0))
    gcp_active_cids = int(
        burn_raw.get("gcp_active_cids") if burn_raw.get("gcp_active_cids") is not None else (snap.get("gcp_active_cids") or 0)
    )

    tpm_warn = _env_int(active_env, "FAIZ_GCP_TPM_WARN", 1_000_000)
    tpm_alert = _env_int(active_env, "FAIZ_GCP_TPM_ALERT", 2_000_000)
    rpm_warn = _env_int(active_env, "FAIZ_GCP_RPM_WARN", 12)
    rpm_alert = _env_int(active_env, "FAIZ_GCP_RPM_ALERT", 20)

    adc_ok = snap.get("adc_ok") if isinstance(snap.get("adc_ok"), bool) else None
    adc_project_id = str(
        snap.get("adc_project_id")
        or ch_raw.get("quota_project")
        or active_env.get("FAIZ_GCP_PROJECT")
        or active_env.get("GOOGLE_CLOUD_PROJECT")
        or ""
    ).strip()
    adc_error = str(snap.get("adc_error")).strip() if snap.get("adc_error") else None

    gcp_gate = str(
        snap.get("gcp_gate")
        or compute_gcp_gate(
            gcp_tpm_60=gcp_tpm_60,
            gcp_rpm_60=gcp_rpm_60,
            adc_ok=adc_ok,
            tpm_warn=tpm_warn,
            tpm_alert=tpm_alert,
            rpm_warn=rpm_warn,
            rpm_alert=rpm_alert,
        )
    )

    has_gcp_data = (
        gcp_count > 0
        or gcp_tpm_60 > 0
        or gcp_rpm_60 > 0
        or gcp_active_cids > 0
        or adc_ok is not None
        or gcp_has_burn
        or auth_method == "adc"
    )
    channel_mode = "gcp" if (active_env.get("AGY_ADC_AUTH") == "1" or (not has_sub_quotas and has_gcp_data)) else "sub"

    preset = _infer_preset(norm_cfg)
    config_summary = {
        "preset": preset,
        "style": norm_cfg["style"],
        "theme": norm_cfg["theme"],
        "icons": norm_cfg["icons"],
        "language": norm_cfg["language"],
        "quota_precision": norm_cfg["quota_precision"],
    }

    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.fromtimestamp(ts, timezone.utc).isoformat(),
        "channel": {
            "mode": channel_mode,
            "auth_method": auth_method,
            "sub_count": sub_count,
            "gcp_count": gcp_count,
            "quota_project": adc_project_id,
            "adc_ok": adc_ok,
            "adc_error": adc_error,
            "quota_gate": quota_gate,
            "gcp_gate": gcp_gate,
        },
        "freshness": {
            "has_snapshot": has_snapshot,
            "fetched_at": snap.get("fetched_at"),
            "fetched_epoch": fetched_ep,
            "age_seconds": age_seconds,
            "stale": is_stale,
            "source": str(snap.get("source") or ("none" if not has_snapshot else "cache")),
            "refresh_error": eff_refresh_err,
        },
        "quotas": quotas,
        "burn": {
            "tokens_1h": tokens_1h,
            "tokens_24h": tokens_24h,
            "cache_hit_rate": round(cache_hit_rate, 4),
            "active_sessions": active_sessions,
            "by_model_24h": by_model_24h,
            "top_models_24h": top_models,
            "by_channel": by_channel,
            "show_channel_split": show_channel_split,
        },
        "gcp": {
            "tpm_60": gcp_tpm_60,
            "rpm_60": gcp_rpm_60,
            "active_cids": gcp_active_cids,
            "tpm_warn": tpm_warn,
            "tpm_alert": tpm_alert,
            "rpm_warn": rpm_warn,
            "rpm_alert": rpm_alert,
            "adc_ok": adc_ok,
            "adc_project_id": adc_project_id,
            "adc_error": adc_error,
            "gate": gcp_gate,
            "tokens_1h": by_channel["gcp"]["tokens_1h"],
            "tokens_24h": by_channel["gcp"]["tokens_24h"],
        },
        "alerts": active_alerts,
        "config": config_summary,
    }


def _make_palette(theme_name: str, *, truecolor: bool) -> dict[str, str]:
    if not truecolor:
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
            "gemini": "\x1b[36m",
            "claude": "\x1b[33m",
            "gcp": "\x1b[36m",
            "info": "\x1b[34m",
        }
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
        "gemini": f"\x1b[38;2;{ic['gemini']}m",
        "claude": f"\x1b[38;2;{ic['claude']}m",
        "gcp": f"\x1b[38;2;{ic['gcp']}m",
        "info": f"\x1b[38;2;{ic['context']}m",
    }


def _render_segments(segments: list[tuple[str, str]], max_w: int, *, use_color: bool) -> str:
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
        if use_color and style:
            out.append(f"{style}{text}{RST}")
        else:
            out.append(text)
        used += tw
    return "".join(out)


def _bar_segments(
    ratio: float,
    cells: int,
    *,
    full_ch: str,
    empty_ch: str,
    full_style: str,
    empty_style: str,
) -> list[tuple[str, str]]:
    clamped = max(0.0, min(1.0, float(ratio)))
    filled = int(round(clamped * cells))
    if clamped > 0.0 and filled == 0:
        filled = 1
    filled = max(0, min(cells, filled))
    segs: list[tuple[str, str]] = []
    if filled > 0:
        segs.append((full_ch * filled, full_style))
    if filled < cells:
        segs.append((empty_ch * (cells - filled), empty_style))
    return segs


def _section_rule(title: str, width: int, pal: dict[str, str], *, use_color: bool) -> str:
    prefix = "-- "
    suffix_sep = " "
    title_max = max(8, width - 6)
    clean_title = cm.truncate_to_width(title, title_max, ellipsis="..")
    used = cm.disp_width(prefix) + cm.disp_width(clean_title) + cm.disp_width(suffix_sep)
    dashes = max(2, width - used)
    return _render_segments(
        [(prefix, pal["rule"]), (clean_title, pal["section"]), (suffix_sep + ("-" * dashes), pal["rule"])],
        width,
        use_color=use_color,
    )


def _quota_tone(pct: float) -> str:
    if pct < 20.0:
        return "alert"
    if pct < 50.0:
        return "warn"
    return "ok"


def _rate_tone(val: int, warn: int, alert: int) -> str:
    if val >= alert:
        return "alert"
    if val >= warn:
        return "warn"
    return "gcp"


def render_board(
    data: Mapping[str, Any],
    *,
    width: int = DEFAULT_MAX_WIDTH,
    use_color: Optional[bool] = None,
    env: Optional[Mapping[str, str]] = None,
) -> str:
    """Render full single-screen telemetry board respecting strict column width and CJK safety."""
    active_env = env if env is not None else os.environ
    w = clamp_width(width)
    cfg = data.get("config") if isinstance(data.get("config"), Mapping) else {}
    lang = "zh" if str(cfg.get("language") or "en") == "zh" else "en"
    t = _LABELS_ZH if lang == "zh" else _LABELS_EN
    icons_mode = str(cfg.get("icons") or "unicode")
    g = _GLYPHS_ASCII if icons_mode == "ascii" else _GLYPHS_UNI
    sep = g["sep"]

    color_on = resolve_use_color(active_env) if use_color is None else bool(use_color)
    theme_name = str(cfg.get("theme") or "google")
    truecolor = _detect_truecolor(dict(active_env), theme_name) if color_on else False
    pal = _make_palette(theme_name, truecolor=truecolor)

    ch = data.get("channel") if isinstance(data.get("channel"), Mapping) else {}
    fresh = data.get("freshness") if isinstance(data.get("freshness"), Mapping) else {}
    quotas = data.get("quotas") if isinstance(data.get("quotas"), Mapping) else {}
    burn = data.get("burn") if isinstance(data.get("burn"), Mapping) else {}
    gcp = data.get("gcp") if isinstance(data.get("gcp"), Mapping) else {}
    alerts = data.get("alerts") if isinstance(data.get("alerts"), list) else []

    ch_mode = str(ch.get("mode") or "sub")
    narrow = w < 62
    indent = "" if narrow else "  "
    lines: list[str] = []

    # ── Section 1: Header (2 lines) ──────────────────────────────────────
    if ch_mode == "gcp":
        adc_ok = ch.get("adc_ok")
        adc_tag = "ADC:OK" if adc_ok is True else ("ADC:ERR" if adc_ok is False else "ADC:--")
        ch_label = f"{t['gcp_channel']} ({adc_tag})"
        ch_style = pal["alert"] if adc_ok is False else pal["gcp"]
    else:
        ch_label = t["sub_channel"]
        ch_style = pal["gemini"]

    title_str = t["title"]
    gap = w - cm.disp_width(title_str) - cm.disp_width(ch_label)
    if gap >= 2:
        lines.append(_render_segments([(title_str, pal["title"]), (" " * gap, ""), (ch_label, ch_style)], w, use_color=color_on))
    else:
        lines.append(_render_segments([(title_str, pal["title"]), (f" {sep} ", pal["dim"]), (ch_label, ch_style)], w, use_color=color_on))

    # Header line 2: freshness + config summary (+ refresh error notice)
    has_snap = bool(fresh.get("has_snapshot"))
    age_sec = fresh.get("age_seconds")
    is_stale = bool(fresh.get("stale"))
    refresh_err = fresh.get("refresh_error")

    fresh_segs: list[tuple[str, str]] = []
    if not has_snap:
        fresh_segs.append((t["no_snapshot"], pal["warn"]))
    else:
        age_str = _fmt_age(int(age_sec), lang=lang) if isinstance(age_sec, int) else "--"
        if narrow:
            lbl_age = f"{age_str}{t['ago']}" if lang == "zh" else f"{age_str} {t['ago']}"
        else:
            lbl_age = f"{t['updated']} {age_str}{t['ago']}" if lang == "zh" else f"{t['updated']} {age_str} {t['ago']}"
        fresh_segs.append((lbl_age, pal["warn"] if is_stale else pal["lbl"]))
        if is_stale:
            fresh_segs.append((f" {t['stale']}", pal["warn"]))

    if refresh_err:
        err_badge = "[ERR:cached]" if narrow else t["refresh_failed"]
        fresh_segs.append((f" {err_badge}", pal["alert"]))

    preset_s = str(cfg.get("preset") or "custom")
    style_s = str(cfg.get("style") or "stream")
    theme_s = str(cfg.get("theme") or "google")
    icons_s = str(cfg.get("icons") or "unicode")
    cfg_full = f"{preset_s}/{style_s} {sep} {theme_s} {sep} {icons_s}"
    cfg_short = f"{style_s} {sep} {theme_s} {sep} {icons_s[:3]}"
    fresh_w = sum(cm.disp_width(s) for s, _ in fresh_segs)
    cfg_str = cfg_full if (fresh_w + 3 + cm.disp_width(cfg_full) <= w) else cfg_short
    header2 = [*fresh_segs, (f" {sep} ", pal["dim"]), (cfg_str, pal["dim"])]
    lines.append(_render_segments(header2, w, use_color=color_on))

    # ── Section 2: Quota Pools & Pace/ETA OR GCP ADC Rate (4-6 lines) ────
    if ch_mode == "gcp":
        lines.append(_section_rule(t["sec_gcp"], w, pal, use_color=color_on))
        tpm = int(gcp.get("tpm_60") or 0)
        rpm = int(gcp.get("rpm_60") or 0)
        tpm_warn = int(gcp.get("tpm_warn") or 1_000_000)
        tpm_alert = int(gcp.get("tpm_alert") or 2_000_000)
        rpm_warn = int(gcp.get("rpm_warn") or 12)
        rpm_alert = int(gcp.get("rpm_alert") or 20)

        tpm_tone = _rate_tone(tpm, tpm_warn, tpm_alert)
        rpm_tone = _rate_tone(rpm, rpm_warn, rpm_alert)

        tpm_lbl = f"{indent}{g['gcp']} TPM " if narrow else f"{indent}{g['gcp']} 60s TPM   "
        rpm_lbl = f"{indent}{g['gcp']} RPM " if narrow else f"{indent}{g['gcp']} 60s RPM   "

        tpm_bar = _bar_segments(
            tpm / max(1, tpm_alert),
            10,
            full_ch=g["bar_full"],
            empty_ch=g["bar_empty"],
            full_style=pal[tpm_tone],
            empty_style=pal["dim"],
        )
        rpm_bar = _bar_segments(
            rpm / max(1, rpm_alert),
            10,
            full_ch=g["bar_full"],
            empty_ch=g["bar_empty"],
            full_style=pal[rpm_tone],
            empty_style=pal["dim"],
        )

        if narrow:
            tpm_val = f" {cm.fmt_tokens(tpm)}/{cm.fmt_tokens(tpm_alert)} (w {cm.fmt_tokens(tpm_warn)})"
            rpm_val = f" {rpm}/{rpm_alert} (w {rpm_warn})"
        else:
            tpm_val = f"  {cm.fmt_tokens(tpm):>6} / {cm.fmt_tokens(tpm_alert):<6} ({t['warn']} {cm.fmt_tokens(tpm_warn)})"
            rpm_val = f"  {str(rpm):>6} / {str(rpm_alert):<6} ({t['warn']} {rpm_warn})"

        lines.append(_render_segments([(tpm_lbl, pal["gcp"]), *tpm_bar, (tpm_val, pal[tpm_tone])], w, use_color=color_on))
        lines.append(_render_segments([(rpm_lbl, pal["gcp"]), *rpm_bar, (rpm_val, pal[rpm_tone])], w, use_color=color_on))

        adc_ok = gcp.get("adc_ok")
        adc_state = "OK" if adc_ok is True else ("ERR" if adc_ok is False else "--")
        adc_style = pal["ok"] if adc_ok is True else (pal["alert"] if adc_ok is False else pal["dim"])
        proj = str(gcp.get("adc_project_id") or "")
        proj_part = f" ({proj})" if proj else ""
        gcp_gate = str(gcp.get("gate") or "GREEN")
        gate_style = pal["alert"] if "ALERT" in gcp_gate else (pal["warn"] if "WARN" in gcp_gate else pal["ok"])
        gcp_cnt = int(ch.get("gcp_count") or 0)
        gcp_cids = int(gcp.get("active_cids") or 0)

        adc_segs: list[tuple[str, str]] = [
            (f"{indent}ADC: ", pal["lbl"]),
            (f"{adc_state}{proj_part}", adc_style),
            (f" {sep} ", pal["dim"]),
            (f"gcp={gcp_cnt}" if narrow else f"{t['active']}: gcp={gcp_cnt}, cids={gcp_cids}", pal["lbl"]),
            (f" {sep} ", pal["dim"]),
            (f"{gcp_gate}" if narrow else f"{t['gate']}: {gcp_gate}", gate_style),
        ]
        if adc_ok is False and gcp.get("adc_error"):
            adc_segs.append((f" {sep} {gcp['adc_error']}", pal["alert"]))
        lines.append(_render_segments(adc_segs, w, use_color=color_on))

        gcp_1h = cm.fmt_tokens(int(gcp.get("tokens_1h") or 0))
        gcp_24h = cm.fmt_tokens(int(gcp.get("tokens_24h") or 0))
        lines.append(
            _render_segments(
                [
                    (f"{indent}{t['gcp_burn']}: ", pal["lbl"]),
                    (f"1h {gcp_1h}", pal["val"]),
                    (f" {sep} ", pal["dim"]),
                    (f"24h {gcp_24h}", pal["val"]),
                ],
                w,
                use_color=color_on,
            )
        )
    else:
        lines.append(_section_rule(t["sec_quotas"], w, pal, use_color=color_on))
        pool_specs = (
            ("gemini_5h", g["gemini"], "Gem 5h" if narrow else "Gemini 5h", pal["gemini"]),
            ("gemini_weekly", g["gemini"], "Gem  W" if narrow else "Gemini  W", pal["gemini"]),
            ("claude_5h", g["claude"], "Cla 5h" if narrow else "Claude 5h", pal["claude"]),
            ("claude_weekly", g["claude"], "Cla  W" if narrow else "Claude  W", pal["claude"]),
        )
        any_pool = any(isinstance(quotas.get(pk), Mapping) and quotas[pk].get("remaining_pct") is not None for pk, _, _, _ in pool_specs)

        if not any_pool:
            lines.append(_render_segments([(f"{indent}{t['no_quota']}", pal["dim"])], w, use_color=color_on))
        else:
            for pk, ic, plabel, fam_style in pool_specs:
                q = quotas.get(pk) if isinstance(quotas.get(pk), Mapping) else {}
                rem_pct = q.get("remaining_pct")
                if not isinstance(rem_pct, (int, float)):
                    row_segs = [
                        (f"{indent}{ic} {plabel}", fam_style),
                        (" " if narrow else "   ", ""),
                        (g["bar_empty"] * 10, pal["dim"]),
                        ("     --", pal["dim"]),
                        (f"  {g['reset']}--", pal["dim"]),
                    ]
                    lines.append(_render_segments(row_segs, w, use_color=color_on))
                    continue

                pct_f = float(rem_pct)
                tone = _quota_tone(pct_f)
                bar_segs = _bar_segments(
                    pct_f / 100.0,
                    10,
                    full_ch=g["bar_full"],
                    empty_ch=g["bar_empty"],
                    full_style=pal[tone],
                    empty_style=pal["dim"],
                )

                reset_sec = q.get("reset_seconds")
                if isinstance(reset_sec, int):
                    reset_str = f"{g['reset']}{cm.fmt_duration(reset_sec)}"
                elif q.get("is_full"):
                    reset_str = f"{g['reset']}{t['full']}"
                else:
                    reset_str = f"{g['reset']}--"

                pace = q.get("pace") if isinstance(q.get("pace"), Mapping) else None
                eta_sec = q.get("eta_seconds")
                has_eta = isinstance(eta_sec, int) and eta_sec > 0

                if pace is not None:
                    br = float(pace.get("burn_rate") or 0.0)
                    pace_status = str(pace.get("status") or "on_pace")
                    pace_style = pal["alert"] if (has_eta or br >= 1.25) else (pal["warn"] if pace_status == "over" else pal["dim"])
                    pace_str = f"{br:.1f}x" if (narrow and has_eta) else f"{br:.2f}x"
                else:
                    pace_style = pal["dim"]
                    pace_str = t["idle"] if q.get("is_full") else "--"

                eta_str = f" ETA ~{cm.fmt_duration(eta_sec)}!" if has_eta else ""

                if narrow:
                    pct_str = f"{int(round(pct_f)):>3d}%" if has_eta else f"{pct_f:5.1f}%"
                    row_segs = [
                        (f"{indent}{ic} {plabel} ", fam_style),
                        *bar_segs,
                        (f" {pct_str}", pal[tone]),
                        (f" {reset_str}", pal["lbl"]),
                        (f" {pace_str}", pace_style),
                    ]
                    if eta_str:
                        row_segs.append((eta_str, pal["alert"]))
                else:
                    pct_str = f"{pct_f:6.2f}%"
                    reset_pad = max(1, 8 - cm.disp_width(reset_str))
                    row_segs = [
                        (f"{indent}{ic} {plabel}   ", fam_style),
                        *bar_segs,
                        (f"  {pct_str}  ", pal[tone]),
                        (reset_str + (" " * reset_pad), pal["lbl"]),
                        (f" {pace_str}", pace_style),
                    ]
                    if eta_str:
                        row_segs.append((eta_str, pal["alert"]))

                lines.append(_render_segments(row_segs, w, use_color=color_on))

        sub_cnt = int(ch.get("sub_count") or 0)
        gcp_cnt = int(ch.get("gcp_count") or 0)
        q_gate = str(ch.get("quota_gate") or "GREEN")
        qg_style = pal["warn"] if "WARN" in q_gate else (pal["alert"] if "ALERT" in q_gate else pal["ok"])
        lines.append(
            _render_segments(
                [
                    (f"{indent}{t['active']}: ", pal["lbl"]),
                    (f"sub={sub_cnt}, gcp={gcp_cnt}", pal["val"]),
                    (f" {sep} ", pal["dim"]),
                    (f"{t['gate']}: ", pal["lbl"]),
                    (q_gate, qg_style),
                ],
                w,
                use_color=color_on,
            )
        )

    # ── Section 3: Token Burn & Cache (4-7 lines) ────────────────────────
    lines.append(_section_rule(t["sec_burn"], w, pal, use_color=color_on))

    tok_1h = cm.fmt_tokens(int(burn.get("tokens_1h") or 0))
    tok_24h = cm.fmt_tokens(int(burn.get("tokens_24h") or 0))
    hit_pct = float(burn.get("cache_hit_rate") or 0.0) * 100.0
    hit_style = pal["ok"] if hit_pct >= 80.0 else (pal["warn"] if hit_pct >= 50.0 else pal["lbl"])
    sess_cnt = int(burn.get("active_sessions") or 0)

    cache_lbl = t["cache_short"] if narrow else t["cache_hit"]
    summary_segs: list[tuple[str, str]] = [
        (f"{indent}1h: ", pal["lbl"]),
        (tok_1h, pal["val"]),
        (f" {sep} ", pal["dim"]),
        ("24h: ", pal["lbl"]),
        (tok_24h, pal["val"]),
        (f" {sep} ", pal["dim"]),
        (f"{cache_lbl}: ", pal["lbl"]),
        (f"{hit_pct:.1f}%", hit_style),
    ]
    if sess_cnt > 0 and not narrow:
        summary_segs.extend([(f" {sep} ", pal["dim"]), (f"{t['sessions']}: ", pal["lbl"]), (str(sess_cnt), pal["val"])])
    lines.append(_render_segments(summary_segs, w, use_color=color_on))

    top_models = burn.get("top_models_24h") if isinstance(burn.get("top_models_24h"), list) else []
    if not top_models:
        lines.append(_render_segments([(f"{indent}{t['no_models']}", pal["dim"])], w, use_color=color_on))
    else:
        bar_cells = 8 if narrow else 10
        # Fixed right block: " " + bar + " " + "100.0%" (6) + " " + " 10.1M" (6)
        right_w = 1 + bar_cells + 1 + 6 + 1 + 6
        indent_w = cm.disp_width(indent)
        name_w = max(10, w - indent_w - right_w)
        for item in top_models:
            if not isinstance(item, Mapping):
                continue
            if item.get("is_others"):
                cnt = int(item.get("count") or 0)
                raw_name = f"{t['others']} ({cnt})"
                name_style = pal["dim"]
                bar_style = pal["dim"]
            else:
                raw_name = str(item.get("model") or "unknown")
                low_name = raw_name.lower()
                name_style = pal["claude"] if ("claude" in low_name or "sonnet" in low_name or "opus" in low_name) else pal["lbl"]
                bar_style = pal["claude"] if ("claude" in low_name or "sonnet" in low_name or "opus" in low_name) else pal["gemini"]

            disp_name = cm.truncate_to_width(raw_name, name_w, ellipsis="..")
            pad = max(0, name_w - cm.disp_width(disp_name))
            share = float(item.get("share") or 0.0)
            tok_str = cm.fmt_tokens(int(item.get("tokens") or 0))
            mbar = _bar_segments(
                share,
                bar_cells,
                full_ch=g["bar_full"],
                empty_ch=g["bar_empty"],
                full_style=bar_style,
                empty_style=pal["dim"],
            )
            row_segs = [
                (f"{indent}{disp_name}{' ' * pad} ", name_style),
                *mbar,
                (f" {share * 100.0:5.1f}%", pal["lbl"]),
                (f" {tok_str:>6}", pal["val"]),
            ]
            lines.append(_render_segments(row_segs, w, use_color=color_on))

    if burn.get("show_channel_split"):
        by_ch = burn.get("by_channel") if isinstance(burn.get("by_channel"), Mapping) else {}
        sub_c = by_ch.get("sub") if isinstance(by_ch.get("sub"), Mapping) else {}
        gcp_c = by_ch.get("gcp") if isinstance(by_ch.get("gcp"), Mapping) else {}
        s1 = cm.fmt_tokens(int(sub_c.get("tokens_1h") or 0))
        s24 = cm.fmt_tokens(int(sub_c.get("tokens_24h") or 0))
        g1 = cm.fmt_tokens(int(gcp_c.get("tokens_1h") or 0))
        g24 = cm.fmt_tokens(int(gcp_c.get("tokens_24h") or 0))
        if narrow:
            ch_segs = [
                (f"{indent}{t['sub_short']} ", pal["gemini"]),
                (f"{s1}/{s24}", pal["val"]),
                (f" {sep} ", pal["dim"]),
                (f"{t['gcp_short']} ", pal["gcp"]),
                (f"{g1}/{g24}", pal["val"]),
            ]
        else:
            ch_segs = [
                (f"{indent}{t['channels']}: ", pal["lbl"]),
                (f"{t['sub_short']} ", pal["gemini"]),
                (f"1h {s1} / 24h {s24}", pal["val"]),
                (f" {sep} ", pal["dim"]),
                (f"{t['gcp_short']} ", pal["gcp"]),
                (f"1h {g1} / 24h {g24}", pal["val"]),
            ]
        lines.append(_render_segments(ch_segs, w, use_color=color_on))

    # ── Section 4: Active Alerts (0 lines when empty, max 4 lines) ───────
    if alerts:
        lines.append(_section_rule(f"{t['sec_alerts']} ({len(alerts)})", w, pal, use_color=color_on))
        max_visible = 3 if len(alerts) <= 3 else 2
        for a in alerts[:max_visible]:
            if not isinstance(a, Mapping):
                continue
            lvl = str(a.get("level") or "warn").lower()
            lvl_style = pal["alert"] if lvl == "alert" else (pal["warn"] if lvl == "warn" else pal["info"])
            lvl_tag = f"[{lvl.upper()}]"
            src = str(a.get("source") or "sys")
            msg = str(a.get("msg") or "")
            if src == "watchdog" and isinstance(a.get("late_seconds"), int):
                tail = f" ({t['late']} {_fmt_ttl(int(a['late_seconds']))})"
            elif isinstance(a.get("ttl_seconds"), int):
                tail = f" ({t['ttl']} {_fmt_ttl(int(a['ttl_seconds']))})"
            else:
                tail = ""

            # Preserve tail (TTL) while letting full raw msg occupy all remaining width!
            prefix_segs = [
                (f"{indent}{g['alert']} ", lvl_style),
                (lvl_tag, lvl_style),
                (f" [{src}] ", pal["dim"]),
            ]
            prefix_w = sum(cm.disp_width(s) for s, _ in prefix_segs)
            tail_w = cm.disp_width(tail)
            msg_budget = max(6, w - prefix_w - tail_w)
            msg_fit = cm.truncate_to_width(msg, msg_budget, ellipsis="..")
            lines.append(
                _render_segments(
                    [*prefix_segs, (msg_fit, pal["val"]), (tail, pal["dim"])],
                    w,
                    use_color=color_on,
                )
            )
        if len(alerts) > max_visible:
            extra = len(alerts) - max_visible
            lines.append(_render_segments([(f"{indent}.. +{extra} {t['more_alerts']}", pal["dim"])], w, use_color=color_on))

    return "\n".join(lines) + "\n"


def run_board(args: Any) -> int:
    """CLI entrypoint for `faiz-statusline board` / `status` / `inspect`."""
    env = os.environ
    cache_dir = Path(env.get("FAIZ_STATUSLINE_CACHE_DIR") or DEFAULT_CACHE_DIR)
    usage_path = cache_dir / "usage_snapshot.json"
    alerts_dir = cache_dir / "alerts.d"
    cfg = load_config()
    now_ts = int(time.time())

    usage: dict[str, Any] = {}
    refresh_error: Optional[str] = None
    do_refresh = bool(getattr(args, "refresh", False))
    auto_first = (not do_refresh) and (not usage_path.exists()) and (env.get("FAIZ_STATUSLINE_NO_BG") != "1")

    if do_refresh or auto_first:
        from .usage_probe import collect_and_persist_usage

        try:
            usage = collect_and_persist_usage(force=do_refresh, cache_dir=cache_dir)
            if usage.get("error"):
                refresh_error = str(usage["error"])[:140]
        except Exception as exc:
            refresh_error = str(exc)[:140]
            usage = _read_json_dict(usage_path)
    else:
        usage = _read_json_dict(usage_path)

    snap_mtime = _file_mtime(usage_path)
    alerts = read_board_alerts(alerts_dir, now_ts)
    data = build_board_data(
        usage=usage,
        cfg=cfg,
        alerts=alerts,
        env=env,
        now_ts=now_ts,
        snapshot_mtime=snap_mtime,
        refresh_error=refresh_error,
    )

    if getattr(args, "json", False):
        print(json.dumps(sanitize_for_json(data), ensure_ascii=False, indent=2))
        return 0

    req_width = getattr(args, "width", None)
    width = clamp_width(req_width) if req_width is not None else default_board_width(env)
    use_color = resolve_use_color(env, no_color_flag=bool(getattr(args, "no_color", False)))
    sys.stdout.write(render_board(data, width=width, use_color=use_color, env=env))
    return 0
