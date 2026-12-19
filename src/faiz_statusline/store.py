"""Atomic usage snapshot persistence with secret redaction and backward-compatible schema.

Sunset When: Antigravity CLI (`agy`) natively persists a machine-readable usage cache.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import time
from typing import Any, Optional

from ._core_math import parse_refresh_seconds
from .config import atomic_write_json

DEFAULT_CACHE_DIR = Path.home() / ".agents" / "cache"

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"), "sk-***"),
    (re.compile(r"\bAIzaSy[A-Za-z0-9_-]{8,}"), "AIzaSy***"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{6,}"), "Bearer ***"),
    (re.compile(r"\bya29\.[A-Za-z0-9._-]{8,}"), "ya29.***"),
)


def redact_secrets(text: str) -> str:
    if not text:
        return text
    out = text
    for pat, repl in _SECRET_PATTERNS:
        out = pat.sub(repl, out)
    return out


def sanitize_for_json(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): sanitize_for_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitize_for_json(v) for v in value]
    if isinstance(value, str):
        return redact_secrets(value)
    return value


def compute_quota_gate(buckets: list[dict[str, Any]]) -> str:
    for b in buckets:
        if "GEMINI MODELS" in str(b.get("group_name") or "").upper():
            for key in ("five_hour_pct", "weekly_pct"):
                pct = b.get(key)
                if isinstance(pct, (int, float)) and pct < 20.0:
                    return "WARN_SUB"
    return "GREEN"


def compute_gcp_gate(
    *,
    gcp_tpm_60: int,
    gcp_rpm_60: int,
    adc_ok: Optional[bool],
    tpm_warn: int = 1_000_000,
    tpm_alert: int = 2_000_000,
    rpm_warn: int = 12,
    rpm_alert: int = 20,
) -> str:
    if adc_ok is False:
        return "ALERT_ADC"
    if gcp_tpm_60 >= tpm_alert or gcp_rpm_60 >= rpm_alert:
        return "ALERT_RATE"
    if gcp_tpm_60 >= tpm_warn or gcp_rpm_60 >= rpm_warn:
        return "WARN_RATE"
    return "GREEN"


def _bucket_flat_fields(buckets: list[dict[str, Any]], fetched_epoch: int) -> dict[str, Any]:
    sub_5h = sub_wk = claude_5h = claude_wk = None
    sub_5h_ref = sub_wk_ref = ""
    for b in buckets:
        up = str(b.get("group_name") or "").upper()
        if "GEMINI MODELS" in up:
            sub_5h = b.get("five_hour_pct")
            sub_wk = b.get("weekly_pct")
            sub_5h_ref = str(b.get("five_hour_refresh") or "")
            sub_wk_ref = str(b.get("weekly_refresh") or "")
        elif "CLAUDE" in up:
            claude_5h = b.get("five_hour_pct")
            claude_wk = b.get("weekly_pct")

    anchor = fetched_epoch if fetched_epoch > 0 else int(time.time())
    sub_5h_reset_at = 0 if "available" in sub_5h_ref.lower() else None
    if sub_5h_reset_at is None:
        s5 = parse_refresh_seconds(sub_5h_ref)
        if s5 is not None:
            sub_5h_reset_at = anchor + s5

    sub_wk_reset_at = 0 if "available" in sub_wk_ref.lower() else None
    if sub_wk_reset_at is None:
        sw = parse_refresh_seconds(sub_wk_ref)
        if sw is not None:
            sub_wk_reset_at = anchor + sw

    return {
        "sub_5h_pct": sub_5h,
        "sub_wk_pct": sub_wk,
        "claude_5h_pct": claude_5h,
        "claude_wk_pct": claude_wk,
        "sub_5h_refresh_text": sub_5h_ref,
        "sub_5h_reset_at_epoch": sub_5h_reset_at,
        "sub_wk_reset_at_epoch": sub_wk_reset_at,
    }


def write_usage_snapshot(snapshot: dict[str, Any], cache_dir: Optional[Path] = None) -> dict[str, Any]:
    """Merge cached buckets on local-only runs and atomically persist usage_snapshot.json."""
    c_dir = cache_dir or DEFAULT_CACHE_DIR
    target = c_dir / "usage_snapshot.json"
    out = sanitize_for_json(dict(snapshot))

    if out.get("source") in ("local", "cache") and target.exists():
        try:
            old = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(old, dict):
                if not out.get("buckets") and old.get("buckets"):
                    out["buckets"] = old["buckets"]
                if not out.get("account") and old.get("account"):
                    out["account"] = old["account"]
                if int(out.get("fetched_epoch") or 0) <= 0:
                    ep = int(old.get("fetched_epoch") or old.get("pty_fetched_epoch") or target.stat().st_mtime)
                    out["fetched_epoch"] = ep
                    out["pty_fetched_epoch"] = ep
                    if old.get("fetched_at"):
                        out["fetched_at"] = old["fetched_at"]
        except Exception:
            pass

    buckets = out.get("buckets") if isinstance(out.get("buckets"), list) else []
    fetched_ep = int(out.get("fetched_epoch") or out.get("pty_fetched_epoch") or 0)
    out["fetched_epoch"] = fetched_ep
    out["pty_fetched_epoch"] = fetched_ep  # Backward compatibility for existing readers
    out.update(_bucket_flat_fields(buckets, fetched_ep))

    ch = out.get("channels") if isinstance(out.get("channels"), dict) else {}
    burn = out.get("burn") if isinstance(out.get("burn"), dict) else {}
    out["sub_count"] = int(ch.get("sub_count") or 0)
    out["gcp_count"] = int(ch.get("gcp_count") or 0)
    out["tokens_1h"] = int(burn.get("tokens_1h") or 0)
    out["tokens_24h"] = int(burn.get("tokens_24h") or 0)
    out["cache_hit_rate"] = float(burn.get("cache_hit_rate") or 0.0)
    out["gcp_tpm_60"] = int(burn.get("gcp_tpm_60") or 0)
    out["gcp_rpm_60"] = int(burn.get("gcp_rpm_60") or 0)
    out["gcp_active_cids"] = int(burn.get("gcp_active_cids") or 0)

    out["quota_gate"] = compute_quota_gate(buckets)
    out["gcp_gate"] = compute_gcp_gate(
        gcp_tpm_60=out["gcp_tpm_60"],
        gcp_rpm_60=out["gcp_rpm_60"],
        adc_ok=out.get("adc_ok"),
        tpm_warn=int(os.environ.get("FAIZ_GCP_TPM_WARN") or 1_000_000),
        tpm_alert=int(os.environ.get("FAIZ_GCP_TPM_ALERT") or 2_000_000),
        rpm_warn=int(os.environ.get("FAIZ_GCP_RPM_WARN") or 12),
        rpm_alert=int(os.environ.get("FAIZ_GCP_RPM_ALERT") or 20),
    )

    atomic_write_json(target, out)
    return out
