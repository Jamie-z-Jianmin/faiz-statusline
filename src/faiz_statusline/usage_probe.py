"""Native `agy usage --json` collector, incremental transcript burn, and lightweight GCP ADC check.

Sunset When: `agy` stdin natively includes complete 24h burn and GCP ADC validity on all tiers.
"""

from __future__ import annotations

from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Optional

from ._core_math import aggregate_gcp_60s, parse_iso_epoch
from .config import atomic_write_json
from .store import DEFAULT_CACHE_DIR, write_usage_snapshot

DEFAULT_BRAIN_DIR = Path.home() / ".gemini" / "antigravity-cli" / "brain"
DEFAULT_CLI_LOG = Path.home() / ".gemini" / "antigravity-cli" / "cli.log"
_MODELS_RE = re.compile(r"Models within this group:\s*([^\r\n]+)")
_AUTH_LOG_RE = re.compile(
    r"applyAuthResult:\s*email=([^,\s]+),\s*authMethod=([a-zA-Z0-9_-]+),\s*quotaProject=([^\s,]*)"
)


def _resolve_agy_bin() -> str:
    for cand in (shutil.which("agy"), "/usr/local/bin/agy", "/opt/homebrew/bin/agy"):
        if cand and os.access(cand, os.X_OK):
            return cand
    return "agy"


def _format_refresh_from_reset(reset_ep: Optional[int], now_ep: int, remaining_fraction: float) -> str:
    if remaining_fraction >= 1.0 or reset_ep is None or reset_ep <= 86400:
        return "Quota available"
    delta = max(0, int(reset_ep - now_ep))
    if delta < 60:
        return "Refreshes in <1m"
    hours, rem = divmod(delta, 3600)
    mins = rem // 60
    return f"Refreshes in {hours}h {mins}m" if hours > 0 else f"Refreshes in {mins}m"


def parse_usage_json(raw_json: str, *, now_epoch: Optional[int] = None) -> dict[str, Any]:
    payload = json.loads(raw_json)
    if not isinstance(payload, dict):
        raise ValueError("Usage JSON root must be an object")
    if str(payload.get("status") or "").upper() == "ERROR":
        raise ValueError("Usage JSON reported ERROR status")
    cmd_data = (payload.get("command") or {}).get("data")
    if not isinstance(cmd_data, dict):
        raise ValueError("Missing command.data in usage JSON")
    groups = cmd_data.get("groups")
    if not isinstance(groups, list) or not groups:
        raise ValueError("Empty or missing groups in usage JSON")

    now_ts = int(time.time()) if now_epoch is None else int(now_epoch)
    buckets: list[dict[str, Any]] = []
    for group in groups:
        if not isinstance(group, dict):
            continue
        group_name = str(group.get("name") or "").strip().upper()
        if not group_name:
            continue
        desc = str(group.get("description") or "")
        m_match = _MODELS_RE.search(desc)
        models = [m.strip() for m in m_match.group(1).split(",") if m.strip()] if m_match else []
        raw_buckets = group.get("buckets")
        if not isinstance(raw_buckets, list) or not raw_buckets:
            continue

        weekly_pct = five_hour_pct = None
        weekly_refresh = five_hour_refresh = ""
        for item in raw_buckets:
            if not isinstance(item, dict):
                continue
            frac = item.get("remaining_fraction")
            if isinstance(frac, bool) or not isinstance(frac, (int, float)) or not (0.0 <= frac <= 1.0):
                raise ValueError(f"Invalid remaining_fraction: {frac!r}")
            reset_raw = item.get("reset_time")
            if reset_raw is None or (isinstance(reset_raw, str) and not reset_raw.strip()):
                if float(frac) >= 1.0:
                    reset_ep = None
                else:
                    raise ValueError(f"Missing reset_time for non-full bucket: {reset_raw!r}")
            else:
                reset_ep = parse_iso_epoch(reset_raw if isinstance(reset_raw, str) else "")
                if reset_ep is None:
                    raise ValueError(f"Invalid reset_time: {reset_raw!r}")

            pct = round(float(frac) * 100.0, 2)
            ref_str = _format_refresh_from_reset(reset_ep, now_ts, float(frac))
            win = str(item.get("window") or "").strip().lower()
            bid = str(item.get("id") or "").strip().lower()
            if win == "weekly" or "weekly" in bid:
                weekly_pct, weekly_refresh = pct, ref_str
            elif win == "5h" or "5h" in bid:
                five_hour_pct, five_hour_refresh = pct, ref_str

        if weekly_pct is not None or five_hour_pct is not None:
            buckets.append({
                "group_name": group_name,
                "models": models,
                "weekly_pct": weekly_pct,
                "weekly_refresh": weekly_refresh,
                "five_hour_pct": five_hour_pct,
                "five_hour_refresh": five_hour_refresh,
            })
    if not buckets:
        raise ValueError("No valid quota buckets parsed from usage JSON")
    return {"account": "", "buckets": buckets}


def _read_cli_auth_info(cli_log_path: Path = DEFAULT_CLI_LOG) -> tuple[str, str, str]:
    if not cli_log_path.exists():
        return ("", "", "")
    try:
        sz = cli_log_path.stat().st_size
        with cli_log_path.open("rb") as fh:
            fh.seek(max(0, sz - 32768))
            tail = fh.read().decode("utf-8", errors="replace")
        matches = _AUTH_LOG_RE.findall(tail)
        if matches:
            email, method, proj = matches[-1]
            return (email.strip(), method.strip(), proj.strip())
    except OSError:
        pass
    return ("", "", "")


def _detect_process_channels() -> tuple[int, int]:
    sub_cnt = gcp_cnt = 0
    try:
        proc = subprocess.run(["ps", "eww", "-ax"], capture_output=True, text=True, timeout=3, check=False)
        for line in (proc.stdout or "").splitlines():
            if "antigravity" not in line and "/agy" not in line:
                continue
            if "usage --json" in line or "faiz-statusline" in line:
                continue
            if "AGY_ADC_AUTH=1" in line:
                gcp_cnt += 1
            elif "/local/bin/agy" in line or "antigravity-cli" in line:
                sub_cnt += 1
    except Exception:
        pass
    return (sub_cnt, gcp_cnt)


def check_gcp_adc_lightweight(cache_dir: Path = DEFAULT_CACHE_DIR, *, timeout_sec: float = 4.0) -> dict[str, Any]:
    """40-line lightweight GCP ADC check (zero cloud/drive dependency, only probes when ADC exists)."""
    adc_path = Path(
        os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
        or (Path.home() / ".config" / "gcloud" / "application_default_credentials.json")
    )
    if not adc_path.is_file():
        return {"adc_ok": None, "adc_project_id": "", "adc_error": None}
    try:
        creds = json.loads(adc_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"adc_ok": False, "adc_project_id": "", "adc_error": f"ADC JSON unreadable: {exc}"}
    proj = str(creds.get("quota_project_id") or os.environ.get("FAIZ_GCP_PROJECT") or os.environ.get("GOOGLE_CLOUD_PROJECT") or "")
    tok_cache = cache_dir / ".gcp_adc_token.json"
    now = time.time()
    if tok_cache.is_file():
        try:
            tc = json.loads(tok_cache.read_text(encoding="utf-8"))
            if float(tc.get("expires_at") or 0) > now + 60 and tc.get("access_token"):
                return {"adc_ok": True, "adc_project_id": proj, "adc_error": None}
        except Exception:
            pass
    if creds.get("type") != "authorized_user" or not creds.get("refresh_token"):
        return {"adc_ok": True if proj else None, "adc_project_id": proj, "adc_error": None}
    try:
        body = urllib.parse.urlencode({
            "client_id": creds.get("client_id", ""),
            "client_secret": creds.get("client_secret", ""),
            "refresh_token": creds.get("refresh_token", ""),
            "grant_type": "refresh_token",
        }).encode("utf-8")
        req = urllib.request.Request("https://oauth2.googleapis.com/token", data=body, method="POST")
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            tok = json.loads(resp.read().decode("utf-8"))
        if tok.get("access_token"):
            atomic_write_json(tok_cache, {"access_token": tok["access_token"], "expires_at": now + int(tok.get("expires_in") or 3600)})
            try:
                os.chmod(tok_cache, 0o600)
            except OSError:
                pass
            return {"adc_ok": True, "adc_project_id": proj, "adc_error": None}
        return {"adc_ok": False, "adc_project_id": proj, "adc_error": "OAuth token response missing access_token"}
    except Exception as exc:
        return {"adc_ok": False, "adc_project_id": proj, "adc_error": str(exc)[:120]}


def collect_transcript_burn(
    *,
    brain_dir: Path = DEFAULT_BRAIN_DIR,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    now_epoch: Optional[int] = None,
) -> dict[str, Any]:
    """Scan recent (<24h mtime) transcript.jsonl files for 1h/24h token burn & cache hit."""
    now_ts = int(time.time()) if now_epoch is None else int(now_epoch)
    cut_1h = now_ts - 3600
    cut_24h = now_ts - 86400
    t1h = t24h = inp_sum = cr_sum = active_sessions = 0
    by_model_24h: dict[str, int] = {}
    ch_map_dir = cache_dir / "ch_map"
    by_ch: dict[str, dict[str, Any]] = {
        "sub": {"tokens_1h": 0, "tokens_24h": 0, "inp": 0, "cr": 0, "sessions": set(), "by_model_24h": {}},
        "gcp": {"tokens_1h": 0, "tokens_24h": 0, "inp": 0, "cr": 0, "sessions": set(), "by_model_24h": {}},
    }

    if brain_dir.is_dir():
        try:
            for conv_dir in brain_dir.iterdir():
                if not conv_dir.is_dir():
                    continue
                tp = conv_dir / ".system_generated" / "logs" / "transcript.jsonl"
                try:
                    st = tp.stat()
                except OSError:
                    continue
                if st.st_mtime < cut_24h:
                    continue
                cid = conv_dir.name
                ch_entries: list[tuple[int, str]] = []
                ch_log = ch_map_dir / f"{cid}.log"
                if ch_log.is_file():
                    try:
                        for ln in ch_log.read_text(encoding="utf-8", errors="ignore").splitlines():
                            ps = ln.split("\t")
                            if len(ps) >= 3 and ps[0].isdigit():
                                ch_entries.append((int(ps[0]), ps[2].strip()))
                    except OSError:
                        pass
                default_ch = ch_entries[-1][1] if ch_entries else "sub"
                if default_ch not in ("sub", "gcp"):
                    default_ch = "sub"

                sess_hit = False
                try:
                    with tp.open("rb") as fh:
                        for bline in fh:
                            if b"PLANNER_RESPONSE" not in bline:
                                continue
                            try:
                                obj = json.loads(bline)
                            except ValueError:
                                continue
                            if not isinstance(obj, dict) or obj.get("type") != "PLANNER_RESPONSE":
                                continue
                            ts = parse_iso_epoch(obj.get("created_at"))
                            if ts is None or ts < cut_24h:
                                continue
                            inp = int(obj.get("input_tokens") or 0)
                            cr = int(obj.get("cache_read_tokens") or 0)
                            out = int(obj.get("output_tokens") or 0)
                            net = inp + out
                            model = str(obj.get("model") or "unknown")
                            ch_k = default_ch
                            t24h += net
                            inp_sum += inp
                            cr_sum += cr
                            by_model_24h[model] = by_model_24h.get(model, 0) + net
                            by_ch[ch_k]["tokens_24h"] += net
                            by_ch[ch_k]["inp"] += inp
                            by_ch[ch_k]["cr"] += cr
                            by_ch[ch_k]["by_model_24h"][model] = by_ch[ch_k]["by_model_24h"].get(model, 0) + net
                            if ts >= cut_1h:
                                t1h += net
                                by_ch[ch_k]["tokens_1h"] += net
                                by_ch[ch_k]["sessions"].add(cid)
                                sess_hit = True
                except OSError:
                    continue
                if sess_hit:
                    active_sessions += 1
        except OSError:
            pass

    gcp_tpm, gcp_rpm, gcp_cids = aggregate_gcp_60s(str(cache_dir / "gcp_win"), now_ts)
    out_by_ch = {}
    for k, v in by_ch.items():
        den = v["inp"] + v["cr"]
        out_by_ch[k] = {
            "tokens_1h": v["tokens_1h"],
            "tokens_24h": v["tokens_24h"],
            "cache_hit_rate": round(v["cr"] / den, 4) if den > 0 else 0.0,
            "active_sessions": len(v["sessions"]),
            "by_model_24h": v["by_model_24h"],
        }
    den_all = inp_sum + cr_sum
    return {
        "tokens_1h": t1h,
        "tokens_24h": t24h,
        "cache_hit_rate": round(cr_sum / den_all, 4) if den_all > 0 else 0.0,
        "active_sessions": active_sessions,
        "by_model_24h": by_model_24h,
        "by_channel": out_by_ch,
        "gcp_tpm_60": gcp_tpm,
        "gcp_rpm_60": gcp_rpm,
        "gcp_active_cids": gcp_cids,
    }


def run_usage_json_probe(
    *,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    cooldown_sec: float = 35.0,
    timeout_sec: float = 20.0,
    force: bool = False,
) -> dict[str, Any]:
    cache_file = cache_dir / "usage_snapshot.json"
    lock_file = cache_dir / "usage_probe.lock"
    cache_dir.mkdir(parents=True, exist_ok=True)

    if not force and cache_file.exists():
        try:
            old = json.loads(cache_file.read_text(encoding="utf-8"))
            ep = float(old.get("fetched_epoch") or old.get("pty_fetched_epoch") or cache_file.stat().st_mtime)
            if old.get("buckets") and (time.time() - ep) <= cooldown_sec:
                return {"buckets": old["buckets"], "account": old.get("account", ""), "source": "cache", "fetched_epoch": int(ep), "stale": bool(old.get("stale", False))}
        except Exception:
            pass

    lock_fd = os.open(str(lock_file), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"buckets": [], "account": "", "source": "cache", "stale": True, "error": "usage probe lock busy"}

        env = os.environ.copy()
        env["FAIZ_NO_DASH"] = "1"
        env["FAIZ_STATUSLINE_SILENT"] = "1"
        env.pop("AGY_ADC_AUTH", None)
        try:
            proc = subprocess.run([_resolve_agy_bin(), "usage", "--json"], env=env, text=True, capture_output=True, timeout=timeout_sec, check=False)
        except subprocess.TimeoutExpired:
            return {"buckets": [], "account": "", "source": "cache", "stale": True, "error": f"agy usage --json timed out ({timeout_sec}s)"}
        except OSError as exc:
            return {"buckets": [], "account": "", "source": "cache", "stale": True, "error": f"agy exec error: {exc}"}

        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()[:160]
            return {"buckets": [], "account": "", "source": "cache", "stale": True, "error": err}
        try:
            parsed = parse_usage_json(proc.stdout)
            return {"buckets": parsed["buckets"], "account": parsed.get("account", ""), "source": "cli_json", "fetched_epoch": int(time.time()), "stale": False}
        except Exception as exc:
            return {"buckets": [], "account": "", "source": "cache", "stale": True, "error": f"parse error: {exc}"}
    finally:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
        except OSError:
            pass
        os.close(lock_fd)


def collect_and_persist_usage(
    *,
    local_only: bool = False,
    force: bool = False,
    cache_dir: Optional[Path] = None,
) -> dict[str, Any]:
    c_dir = cache_dir or DEFAULT_CACHE_DIR
    now_iso = datetime.now(timezone.utc).isoformat()
    email, auth_method, quota_proj = _read_cli_auth_info()
    sub_cnt, gcp_cnt = _detect_process_channels()
    burn = collect_transcript_burn(cache_dir=c_dir)
    if burn["gcp_active_cids"] > gcp_cnt:
        gcp_cnt = burn["gcp_active_cids"]

    probe: dict[str, Any] = {"buckets": [], "account": email, "source": "local", "fetched_epoch": 0, "stale": False}
    if not local_only and os.environ.get("AGY_ADC_AUTH") != "1":
        probe = run_usage_json_probe(cache_dir=c_dir, force=force)
        if not probe.get("account"):
            probe["account"] = email

    adc_info = check_gcp_adc_lightweight(c_dir) if os.environ.get("AGY_ADC_AUTH") == "1" else {"adc_ok": None, "adc_project_id": quota_proj, "adc_error": None}
    snapshot = {
        "fetched_at": now_iso,
        "fetched_epoch": int(probe.get("fetched_epoch") or 0),
        "account": probe.get("account") or email,
        "buckets": probe.get("buckets") or [],
        "channels": {
            "sub_count": sub_cnt,
            "gcp_count": gcp_cnt,
            "quota_project": adc_info.get("adc_project_id") or quota_proj,
            "active_auth_method": "adc" if os.environ.get("AGY_ADC_AUTH") == "1" else (auth_method or "consumer"),
        },
        "burn": burn,
        "source": probe.get("source") or "local",
        "error": probe.get("error"),
        "stale": bool(probe.get("stale", False)),
        "adc_ok": adc_info.get("adc_ok"),
        "adc_project_id": adc_info.get("adc_project_id") or "",
        "adc_error": adc_info.get("adc_error"),
    }
    return write_usage_snapshot(snapshot, cache_dir=c_dir)
