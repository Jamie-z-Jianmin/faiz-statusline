"""Cold subcommand CLI entrypoint for `faiz-statusline` (lazy-loaded only when argv > 1).

Sunset When: Antigravity CLI (`agy`) natively ships full statusLine config & demo tools.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Optional

from . import __version__
from .config import (
    CAPSULE_COLOR_KEYS,
    DEFAULT_CONFIG,
    MODULE_KEYS,
    PRESET_OVERRIDES,
    VALID_CAPSULE_COLOR_TOKENS,
    VALID_COLOR_MODES,
    VALID_ICONS,
    VALID_INDICATORS,
    VALID_LANGUAGES,
    VALID_LINE_GAPS,
    VALID_MOBILE_ROWS,
    VALID_NARROW_STYLES,
    VALID_PRESETS,
    VALID_QUOTA_PRECISIONS,
    VALID_ROW_COLOR_TOKENS,
    VALID_SECONDARY_METRICS,
    VALID_STYLES,
    VALID_THEMES,
    _card_palette,
    _card_section_rule,
    _resolve_card_width,
    format_config_card,
    load_config,
    save_config,
)
from .doctor import format_doctor_output, run_doctor_checks
from .render import render_statusline, run_stdin_statusline
from .usage_probe import collect_and_persist_usage


def _demo_payload(scenario: str) -> tuple[dict, dict, list[dict], dict[str, str]]:
    base_env = {"COLORTERM": "truecolor", "FAIZ_STATUSLINE_NO_BG": "1"}
    payload = {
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
    usage = {"tokens_1h": 640_000, "sub_count": 2, "gcp_count": 0}
    alerts: list[dict] = []

    if scenario == "near-limit":
        payload["context_window"]["used_percentage"] = 84.0
        payload["exceeds_200k_tokens"] = True
        payload["agent_state"] = "waiting_approval"
        payload["quota"]["gemini-5h"] = {"remaining_fraction": 0.18, "reset_in_seconds": 9000}
        alerts = [{"level": "alert", "msg": "OPS WATCHDOG STALE", "priority": 0}]
    elif scenario == "gcp":
        base_env["AGY_ADC_AUTH"] = "1"
        base_env["FAIZ_GCP_PROJECT"] = "demo-gcp-prod"
        usage["adc_ok"] = True
        usage["gcp_count"] = 2
        usage["burn"] = {"by_channel": {"gcp": {"tokens_1h": 1_400_000, "tokens_24h": 18_200_000}}}
    return payload, usage, alerts, base_env


def _format_dual_width_preview(cfg: dict, *, color: bool) -> str:
    payload, usage, alerts, base_env = _demo_payload("normal")
    preview_env = dict(base_env)
    if os.environ.get("NO_COLOR"):
        preview_env["NO_COLOR"] = "1"
    lang_zh = cfg.get("language") == "zh"
    w = _resolve_card_width(None, os.environ)
    pal, rst = _card_palette(str(cfg.get("theme") or "google"), color=color, env=os.environ)
    hdr_title = "实时预览" if lang_zh else "Live Preview"
    lbl_138 = "138c (桌面宽屏)" if lang_zh else "138c (Desktop)"
    lbl_76 = "76c (双分屏)" if lang_zh else "76c (2-Split)"

    out_parts: list[str] = [_card_section_rule(hdr_title, w, pal, rst=rst)]
    for lbl, tw in ((lbl_138, 138), (lbl_76, 76)):
        if rst and pal["dim"]:
            out_parts.append(f"{pal['dim']}{lbl}{rst}")
        else:
            out_parts.append(lbl)
        rendered = render_statusline(
            dict(payload, terminal_width=tw),
            cfg=cfg,
            usage=usage,
            alerts=alerts,
            env=preview_env,
            now_ts=1797650000,
        ).rstrip("\n")
        out_parts.append(rendered)
    return "\n".join(out_parts) + "\n"


def _run_config(args: argparse.Namespace) -> int:
    if getattr(args, "interactive", False):
        from .config_ui import run_setup_ui

        return run_setup_ui()

    deprecated_used: list[str] = []
    if args.indicator is not None:
        deprecated_used.append("--indicator")
    if args.auto_wrap is not None:
        deprecated_used.append("--auto-wrap")
    if deprecated_used:
        print(
            f"warning: {', '.join(deprecated_used)} deprecated and ignored (removed in v1.0.0); legacy keys stripped on save.",
            file=sys.stderr,
        )

    mutated = any([
        args.reset,
        args.clear_colors,
        args.preset,
        args.lang,
        args.style,
        args.narrow_style,
        args.icons,
        args.mobile_rows,
        args.secondary,
        args.theme,
        args.color_mode,
        args.quota_precision,
        args.row_colors,
        args.top_gap,
        args.line_gap,
        args.max_width is not None,
        args.compaction_limit is not None,
        args.enable,
        args.disable,
        args.capsule_color,
    ])

    if args.reset:
        cfg = dict(DEFAULT_CONFIG)
        cfg["modules"] = dict(DEFAULT_CONFIG["modules"])
        cfg["capsule_colors"] = dict(DEFAULT_CONFIG["capsule_colors"])
        cfg["row_colors"] = list(DEFAULT_CONFIG["row_colors"])
    else:
        cfg = load_config()

    if args.preset and args.preset in PRESET_OVERRIDES:
        cfg.update(PRESET_OVERRIDES[args.preset])

    for attr, key in (
        ("lang", "language"), ("style", "style"), ("narrow_style", "narrow_style"),
        ("icons", "icons"), ("mobile_rows", "mobile_rows"),
        ("secondary", "secondary_metric"), ("theme", "theme"),
        ("color_mode", "color_mode"), ("quota_precision", "quota_precision"),
    ):
        val = getattr(args, attr, None)
        if val is not None:
            cfg[key] = val
    if args.top_gap is not None:
        cfg["top_gap"] = args.top_gap == "on"
    if args.line_gap is not None:
        cfg["line_gap"] = "blank" if args.line_gap == "on" else ("none" if args.line_gap == "off" else args.line_gap)
    if args.max_width is not None:
        cfg["max_width"] = max(0, int(args.max_width))
    if args.compaction_limit is not None:
        cfg["compaction_limit"] = max(0, int(args.compaction_limit))
    if args.row_colors:
        toks = [t.strip().lower() for t in args.row_colors.split(",") if t.strip()]
        invalid = [t for t in toks if t not in VALID_ROW_COLOR_TOKENS]
        if invalid:
            raise SystemExit(f"Unknown row color: {invalid[0]}")
        cfg["row_colors"] = toks
    if args.enable:
        for k in (x.strip() for x in args.enable.split(",") if x.strip()):
            if k not in MODULE_KEYS:
                raise SystemExit(f"Unknown module: {k} (valid: {', '.join(MODULE_KEYS)})")
            cfg["modules"][k] = True
    if args.disable:
        for k in (x.strip() for x in args.disable.split(",") if x.strip()):
            if k not in MODULE_KEYS:
                raise SystemExit(f"Unknown module: {k} (valid: {', '.join(MODULE_KEYS)})")
            cfg["modules"][k] = False
    if args.clear_colors:
        cfg["capsule_colors"] = {k: "auto" for k in CAPSULE_COLOR_KEYS}
    if args.capsule_color:
        for pair in args.capsule_color:
            if "=" not in pair:
                raise SystemExit(f"Invalid --capsule-color {pair!r}")
            ck, cv = (p.strip().lower() for p in pair.split("=", 1))
            if ck not in CAPSULE_COLOR_KEYS or cv not in VALID_CAPSULE_COLOR_TOKENS:
                raise SystemExit(f"Invalid capsule color pair: {pair!r}")
            cfg["capsule_colors"][ck] = cv

    if mutated or deprecated_used:
        cfg = save_config(cfg)

    use_json = bool(args.json) or (
        not sys.stdout.isatty()
        and not args.show
        and os.environ.get("FORCE_COLOR") != "1"
    )
    if use_json:
        print(json.dumps(cfg, ensure_ascii=False, indent=2))
        return 0

    if os.environ.get("NO_COLOR"):
        use_color = False
    elif os.environ.get("FORCE_COLOR") == "1":
        use_color = True
    else:
        use_color = sys.stdout.isatty()

    sys.stdout.write(format_config_card(cfg, color=use_color))
    if mutated:
        sys.stdout.write(_format_dual_width_preview(cfg, color=use_color))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="faiz-statusline", description=f"Faiz StatusLine v{__version__}")
    p.add_argument("--once-json", action="store_true", help="Refresh local usage_snapshot.json and print JSON")
    p.add_argument("--local-only", action="store_true", help="With --once-json, skip `agy usage --json` call")
    p.add_argument("--quota-only", action="store_true", help="Alias for --once-json compatibility")
    p.add_argument("--no-pty", action="store_true", help="Deprecated alias for --local-only")
    p.add_argument("--unlock-dir", help="Internal lock directory to remove when background refresh finishes")
    sub = p.add_subparsers(dest="subcmd")

    rp = sub.add_parser("render", help="Render statusline from stdin or demo widths")
    rp.add_argument("--demo", action="store_true", help="Render built-in sample payloads")
    rp.add_argument("--width", default="40,54,84,140", help="Comma-separated widths for --demo (e.g. 40,54,84,140)")
    rp.add_argument("--scenario", choices=("normal", "near-limit", "gcp"), default="normal")
    rp.add_argument("--preset", choices=VALID_PRESETS, help="Override preset (pills|stream) for --demo")
    rp.add_argument("--theme", choices=VALID_THEMES, help="Override theme for --demo")
    rp.add_argument("--style", choices=VALID_STYLES, help="Override style for --demo")
    rp.add_argument("--icons", choices=VALID_ICONS, help="Override icon pack for --demo")
    rp.add_argument("--mobile-rows", choices=VALID_MOBILE_ROWS, help="Override mobile row mode for --demo")

    cp = sub.add_parser("config", help="View or update statusline_config.json")
    cp.add_argument("-i", "--interactive", action="store_true", help="Launch interactive zero-dep configurator")
    cp.add_argument("--show", action="store_true", help="Force readable 3-tier config card output")
    cp.add_argument("--json", action="store_true", help="Output raw normalized JSON config")
    cp.add_argument("--reset", action="store_true", help="Reset all settings to defaults")
    cp.add_argument("--clear-colors", action="store_true", help="Reset all capsule_colors overrides back to auto")
    cp.add_argument("--preset", choices=VALID_PRESETS, help="Apply built-in scheme preset (pills=1A, stream=2)")
    cp.add_argument("--lang", choices=VALID_LANGUAGES)
    cp.add_argument("--style", choices=VALID_STYLES)
    cp.add_argument("--narrow-style", choices=VALID_NARROW_STYLES)
    cp.add_argument("--icons", choices=VALID_ICONS)
    cp.add_argument("--mobile-rows", choices=VALID_MOBILE_ROWS)
    # Sunset When: v1.0.0
    cp.add_argument("--indicator", choices=VALID_INDICATORS, help=argparse.SUPPRESS)
    cp.add_argument("--secondary", choices=VALID_SECONDARY_METRICS)
    cp.add_argument("--theme", choices=VALID_THEMES)
    cp.add_argument("--color-mode", choices=VALID_COLOR_MODES)
    cp.add_argument("--quota-precision", choices=VALID_QUOTA_PRECISIONS)
    cp.add_argument("--row-colors")
    cp.add_argument("--top-gap", choices=("on", "off"))
    cp.add_argument("--line-gap", choices=(*VALID_LINE_GAPS, "on", "off"))
    # Sunset When: v1.0.0
    cp.add_argument("--auto-wrap", choices=("on", "off"), help=argparse.SUPPRESS)
    cp.add_argument("--max-width", type=int)
    cp.add_argument("--compaction-limit", type=int)
    cp.add_argument("--enable")
    cp.add_argument("--disable")
    cp.add_argument("--capsule-color", action="append")

    sub.add_parser("setup", help="Launch interactive zero-dep configurator with live preview")

    dp = sub.add_parser("doctor", help="Run pure StatusLine health checks")
    dp.add_argument("--markdown", action="store_true")
    dp.add_argument("--json", action="store_true")

    bp = sub.add_parser(
        "board",
        aliases=["status", "inspect"],
        help="Show full single-screen telemetry board",
    )
    bp.add_argument("-r", "--refresh", action="store_true", help="Refresh usage_snapshot.json synchronously before rendering")
    bp.add_argument("--json", action="store_true", help="Output structured JSON telemetry (schema_version=1)")
    bp.add_argument("--width", type=int, default=None, help="Target render width (clamped to 48..140)")
    bp.add_argument("--no-color", action="store_true", help="Disable ANSI color escapes")
    return p


def main(argv: Optional[list[str]] = None) -> int:
    raw_args = sys.argv[1:] if argv is None else argv
    if not raw_args:
        run_stdin_statusline()
        return 0
    args = build_parser().parse_args(raw_args)
    if args.once_json:
        try:
            snap = collect_and_persist_usage(local_only=bool(args.local_only or args.no_pty))
            print(json.dumps(snap, ensure_ascii=False, indent=2))
            return 0
        finally:
            if args.unlock_dir:
                try:
                    os.rmdir(args.unlock_dir)
                except OSError:
                    pass
    if args.subcmd == "setup":
        from .config_ui import run_setup_ui

        return run_setup_ui()
    if args.subcmd == "config":
        return _run_config(args)
    if args.subcmd == "doctor":
        rep = run_doctor_checks()
        print(format_doctor_output(rep, as_json=args.json, as_markdown=args.markdown))
        return 0 if rep["ok"] else 1
    if args.subcmd in ("board", "status", "inspect"):
        from .board import run_board

        return run_board(args)
    if args.subcmd == "render":
        if not args.demo:
            run_stdin_statusline()
            return 0
        cfg = load_config()
        if args.preset and args.preset in PRESET_OVERRIDES:
            cfg.update(PRESET_OVERRIDES[args.preset])
        if args.theme:
            cfg["theme"] = args.theme
        if args.style:
            cfg["style"] = args.style
        if args.icons:
            cfg["icons"] = args.icons
        if args.mobile_rows:
            cfg["mobile_rows"] = args.mobile_rows
        payload, usage, alerts, env = _demo_payload(args.scenario)
        widths = [int(w.strip()) for w in args.width.split(",") if w.strip().isdigit()]
        for w in widths:
            p2 = dict(payload, terminal_width=w)
            print(f"=== width={w} ({args.scenario}) ===")
            sys.stdout.write(render_statusline(p2, cfg=cfg, usage=usage, alerts=alerts, env=env, now_ts=1797650000))
        return 0
    run_stdin_statusline()
    return 0


if __name__ == "__main__":
    sys.exit(main())
