# Faiz StatusLine (`agy statusline`)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776ab.svg)](pyproject.toml)
[![Dependencies: 0](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](pyproject.toml)

**Zero-dependency, sub-60ms (`A-Strict` `python3 -S`) Split-Rail TrueColor StatusLine for [Antigravity CLI](https://antigravity.google) (`agy`).**

---

## Visual Showcase (Two Built-In Presets)

### Preset 1: `stream` — Borderless Telemetry Stream
> `faiz-statusline config --preset stream` · 1 line on desktop (`≥112c`), natural 2 lines on 2/3/4-split panes & mobile (`36c+`), aligned flush with `agy`'s native header.

![Faiz StatusLine — Borderless Telemetry Stream preset across 138c, 76c, 50c, and 38c widths](docs/assets/scheme_stream.png)

### Preset 2: `pills` — Split-Rail Micro-Pills (Google Material 3 Dark)
> `faiz-statusline config --preset pills` · Content-hugging Google GM3 tonal micro-pills with blank-line breathing gap, silent-when-healthy alerts, and isolated GCP ADC telemetry.

![Faiz StatusLine — Split-Rail Micro-Pills preset across desktop, high-pressure alert, GCP ADC, and mobile widths](docs/assets/scheme_pills.png)

---

## Highlights

- **Sub-60ms Zero-Dependency `A-Strict` Kernel**: Pure Python 3.12 standard library (0 third-party packages), managed Python symlink (`~/.local/share/faiz-statusline/python3 -S`), precompiled `.pyc`, CI-enforced import firewall, and pure-`os` POSIX double-fork detached refresh (zero `subprocess` import on hot path, zero FD leak).
- **Resilient `stdin` Protocol (`agy#698` Safe)**: 1.0s `select` deadline + immediate early exit as soon as a complete JSON object parses (never hangs on unclosed stdin), plus clean `EPIPE` exit.
- **High-Signal, Silent-When-Healthy Telemetry (Zero Extra Network I/O)**:
  - **Single Effective Context Ceiling**: Clean effective percentage (`67% !200k`, zero cluttered bars) inferring `agy`'s server auto-compact budget + `>200k` warning badge.
  - **Silent-When-Healthy Prompt Cache**: Clean hit % when warm (`⧉ Cache 99.2%`); surfaces amber `TTL` countdown only when cooling (`3–4m`) and red `cold!` at `≥4m`.
  - **Dual-Pool Quota Pace & Reset Fallback**: Shows `5h / W` Gemini & Claude quotas; distinguishes the active pool via tinted Google Material 3 surfaces (zero redundant `*`), silently folds untouched inactive `100%` pools, auto-compacts below `100c` so both pools coexist cleanly, surfaces `(↻reset)` only on red alert (`<20%`), and surfaces `↑~ETA!` only when burn rate exceeds `1.05×`.
  - **Isolated GCP ADC 60s Rate (`AGY_ADC_AUTH=1`)**: Switches Row 2 to multi-process 60s `GCP TPM∙RPM∙Np`, `!ADC` guard, and GCP `1h/24h` burn without touching subscription probes.
  - **Pure `stdin` Approval & Orchestrator Badges**: Elevates waiting-approval/error states to the top-priority alert strip and shows Orchestrator state directly from `stdin`.
  - **Extensible Read-Only `alerts.d/*.json` Slot**: Zero lines when healthy; renders at most 1 compact alert strip when external tools drop JSON alert cards (with optional `_watchdog.json` dead-man's switch).
- **Google Official Dark Palettes & 3-Tier Semantic Icons (`36–300+` cols)**:
  - **2 Built-in Presets**: `--preset stream` (borderless) and `--preset pills` (`pill_flat` + blank breathing row).
  - **4 Google Official Dark Themes**: `google` / `gm3` (Gemini & AI Studio Material 3 Dark), `google_core` (Classic 4-Color 300-Tone), `google_tonal` (M3 High-Contrast Filled Tonal), `google_quiet` (Quiet Console), plus `nord`, `tokyo_night`, `catppuccin`, and `ansi`.
  - **3-Tier Semantic Icon Packs (`--icons unicode|nerd|ascii`)**: Default `unicode` strictly uses `eaw=N` 1-cell symbols (`◫ ⧉ » ✦ ✻ ⛁ ☁ ⚑`) for zero CJK locale width drift; `nerd` unlocks Nerd Font v3 glyphs.
  - **Styles**: `pill_flat`, `pill_round` (Powerline caps), `stream`, `clean`, `outline`, `capsule`, `ghost`, `powerline`, `pill`, `minimal`.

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
faiz-statusline render --demo --width 38,50,76,138
faiz-statusline config --preset stream   # Borderless Telemetry Stream
faiz-statusline config --preset pills    # Split-Rail Micro-Pills + blank line gap
```

### Customization Examples

```bash
faiz-statusline config --style pill_round        # Powerline rounded pills (Nerd Font)
faiz-statusline config --icons nerd              # Nerd Font v3 glyphs
faiz-statusline config --theme google_core       # google | google_core | google_tonal | google_quiet | ansi
faiz-statusline config --line-gap blank          # blank | none | rule
faiz-statusline config --mobile-rows 3           # 2 | 3 rows on <46c mobile terminals
```

## Development & Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
./.agents/verify/smoke.sh
```

## License

[MIT](LICENSE)
