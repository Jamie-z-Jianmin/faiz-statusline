# Faiz StatusLine (`faiz-statusline`)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776ab.svg)](pyproject.toml)
[![Dependencies: 0](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](pyproject.toml)

**Zero-dependency, sub-60ms (`A-Strict` `python3 -S`) Split-Rail Micro-Pills TrueColor StatusLine for [Antigravity CLI](https://antigravity.google) (`agy`).**

## Highlights

- **Sub-60ms Zero-Dependency `A-Strict` Kernel**: Pure Python 3.12 standard library (0 third-party packages), managed Python symlink (`~/.local/share/faiz-statusline/python3 -S`), precompiled `.pyc`, CI-enforced import firewall, and pure-`os` POSIX double-fork detached refresh (zero `subprocess` import on hot path, zero FD leak).
- **Resilient `stdin` Protocol (`agy#698` Safe)**: 1.0s `select` deadline + immediate early exit as soon as a complete JSON object parses (never hangs on unclosed stdin), plus clean `EPIPE` exit.
- **High-Signal Native Telemetry (Zero Extra Network I/O)**:
  - **Single Effective Context Ceiling**: Clean effective percentage (`56% !200k`, zero cluttered bars or redundant token ratios) inferring `agy`'s server auto-compact budget + `>200k` warning badge.
  - **Silent-When-Healthy Prompt Cache TTL**: Shows clean hit % when warm (`⧉ Cache 99.4%`); surfaces remaining `TTL` countdown only when cooling (`3–4m`) and `cold!` at `≥4m`.
  - **Silent-When-Healthy Inline Quota Pace & Reset Fallback**: Shows 5h/W Gemini & 3P quotas; distinguishes the active pool via tinted Google Material 3 surfaces (zero redundant `*`), silently folds untouched inactive `100%` pools, surfaces `(↻reset)` only on red alert (`<20%`), and surfaces `↑~ETA!` only when burn rate exceeds `1.05×`.
  - **Isolated GCP ADC 60s Rate (`AGY_ADC_AUTH=1`)**: Switches Row 2 to multi-process 60s `GCP TPM·RPM·Np`, `!ADC` guard, and GCP 1h/24h burn without touching subscription probes.
  - **Pure `stdin` Approval & Orchestrator Badges**: Elevates waiting-approval/error states to the bottom alert strip and shows Orchestrator state directly from `stdin`.
  - **Extensible Read-Only `alerts.d/*.json` Slot**: Zero lines when healthy; renders at most 1 compact alert strip when external tools drop JSON alert cards (with optional `_watchdog.json` dead-man's switch).
- **Split-Rail Micro-Pills & Google Official Dark Palettes (`36–300+` cols)**:
  - **Grid-Free Split-Rail Engine**: Row 1 (Context & Cache ↔ Speed) + Row 2 (Quota ↔ Session Burn) with per-capsule balanced step-down—zero dead internal box padding and seamless scaling down to 3-split panes (`54c`) and mobile (`40c`, `2` or `3` rows).
  - **4 Google Official Dark Themes**: `google` / `gm3` (Gemini & AI Studio Material 3 Dark), `google_core` (Classic 4-Color 300-Tone), `google_tonal` (M3 High-Contrast Filled Tonal), `google_quiet` (Quiet Console), plus `nord`, `tokyo_night`, `catppuccin`, and `ansi`.
  - **2 Built-in Scheme Presets (`--preset pills|stream`)**: `pills` (Scheme 1A: `pill_flat` micro-pills + `line_gap: blank` breathing row) and `stream` (Scheme 2: borderless Telemetry Stream, 1 line on wide `≥112c` & natural 2 lines on splits/mobile).
  - **3-Tier Semantic Icon Packs (`--icons unicode|nerd|ascii`)**: Default `unicode` uses strictly `eaw=N` 1-cell symbols (`◫ ⧉ » ✦ ✻ ⛁ ☁ ⚑`); `nerd` unlocks Nerd Font v3 glyphs.
  - **Styles**: `pill_flat`, `pill_round`, `stream`, `clean`, `outline`, `capsule`, `ghost`, `powerline`, `pill`, `minimal`.

## Quick Start

### One-Line Installer (macOS & Linux)

```bash
curl -fsSL https://faiz-statusline.pages.dev/install.sh | bash -s -- --wire-settings
```

### From Git Clone

```bash
git clone https://github.com/Jamie-z-Jianmin/faiz-statusline.git
cd faiz-statusline
./install.sh --wire-settings

faiz-statusline doctor
faiz-statusline render --demo --width 40,54,76,140
faiz-statusline config --preset stream   # Scheme 2: borderless Telemetry Stream
faiz-statusline config --preset pills    # Scheme 1A: Split-Rail Micro-Pills + blank line gap
```

## Development & Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
./.agents/verify/smoke.sh
```

## License

[MIT](LICENSE)
