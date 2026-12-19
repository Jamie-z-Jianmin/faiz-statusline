# Faiz StatusLine (`agy statusline`)

**English** | [简体中文](README.zh-CN.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776ab.svg)](pyproject.toml)
[![Dependencies: 0](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](pyproject.toml)
[![Version: 0.8.0](https://img.shields.io/badge/version-0.8.0-8ab4f8.svg)](pyproject.toml)

**Zero-dependency, sub-60ms (`A-Strict` `python3 -S`) Split-Rail TrueColor StatusLine & Telemetry Board for [Antigravity CLI](https://antigravity.google) (`agy`).**

Pure Python 3.12 standard library · precompiled `.pyc` + import firewall · `agy#698`-safe `1.0s` `select` stdin reader · zero extra network I/O on render hot path · `36–300+` cols zero-overflow geometry.

---

## 1. Dual-Preset Visual Showcase

### Preset 1: `stream` — Borderless Telemetry Stream
> `faiz-statusline config --preset stream` · 1 line on desktop (`≥112c`), natural 2 lines on 2/3/4-split panes & mobile (`36c+`), aligned flush with `agy`'s native header.

![Faiz StatusLine — Borderless Telemetry Stream preset across 138c, 76c, 50c, and 38c widths](docs/assets/scheme_stream.png)

### Preset 2: `pills` — Split-Rail Micro-Pills (Google Material 3 Dark)
> `faiz-statusline config --preset pills` · 1 line on desktop (`≥126c`), 2 rows with blank breathing gap on splits (`46–125c`), compact 2 rows on mobile (`<46c`).

![Faiz StatusLine — Split-Rail Micro-Pills preset across 138c, 76c, 50c, and 38c widths](docs/assets/scheme_pills.png)

---

## 2. Full Telemetry Board (`board` / `status` / `inspect`)

Run `faiz-statusline board` (aliases: `status`, `inspect`) anytime for an on-demand, single-screen telemetry dashboard covering Subscription Dual-Pool Pace/ETA, 1h/24h per-model token burn, active `alerts.d` warnings, and isolated GCP ADC (`AGY_ADC_AUTH=1`) 60s TPM/RPM rate gates.

```bash
faiz-statusline board              # Instant cached board (auto-sized 48–88c)
faiz-statusline board -r           # Synchronous refresh via `agy usage --json` before render
faiz-statusline status --width 100 # Custom target width (clamped to 48..140 cols)
faiz-statusline inspect --json     # Structured JSON output (schema_version=1, redacted)
faiz-statusline board --no-color   # Plain text output for logs or pipes
```

![Faiz StatusLine — Full Telemetry Board in Subscription mode and GCP ADC mode](docs/assets/board_overview.png)

---

## 3. Backend Customization (`faiz-statusline setup` & `config`)

Launch the **zero-dependency interactive configurator** with live dual-width (`138c` + `76c`) preview and instant `en`/`zh` switching:

```bash
faiz-statusline setup       # Interactive TUI configurator (alias: faiz-statusline config -i)
```

For scripted or one-shot updates, `faiz-statusline config` prints a 3-tier readable configuration card in TTYs (plus a live dual-width preview after any mutation) or normalized JSON when piped / with `--json`:

![Faiz StatusLine — Config card with live dual-width preview and 4 dark themes at 76c](docs/assets/custom_themes.png)

| Flag | Values / Default | Purpose |
| :--- | :--- | :--- |
| `-i` / `--interactive` | flag (or `faiz-statusline setup`) | Launch zero-dep interactive configurator with live dual-width preview |
| `--preset` | `pills` \| `stream` | Switch built-in scheme preset (`pill_flat`+blank vs borderless `stream`) |
| `--theme` | `google` (`gm3`), `google_core`, `google_tonal`, `google_quiet`, `nord`, `tokyo_night`, `catppuccin`, `ansi` | 8 themes (4 Google Dark + 3 classic + ANSI16 fallback) |
| `--style` | `pill_flat`, `pill_round`, `stream`, `clean`, `outline`, `capsule`, `ghost`, `powerline`, `pill`, `minimal` | 10 capsule geometries (`--narrow-style` overrides narrow panes) |
| `--icons` | `unicode` (default) \| `nerd` \| `ascii` | 3-tier packs (`unicode` uses `eaw=N` 1-cell glyphs for zero CJK drift) |
| `--enable` / `--disable` | `context,cache,speed,quota,sessions` | Toggle individual telemetry capsules on or off |
| `--capsule-color` | `KEY=auto\|blue\|green\|yellow\|red\|slate\|muted` (repeatable) | Override surface tone for `context,cache,speed,gemini,claude,gcp,sessions,agent` |
| `--clear-colors` | flag | Reset all `--capsule-color` overrides back to `auto` |
| `--color-mode` / `--row-colors` | `semantic` \| `row` · CSV of `blue,green,yellow,red,slate,muted` | Semantic state tinting vs uniform per-row palette |
| `--compaction-limit` | integer tokens (`0` = auto) | Override inferred effective auto-compact context ceiling |
| `--line-gap` | `blank` \| `none` \| `rule` | Spacing between Row 1 and Row 2 on split panes |
| `--mobile-rows` | `2` \| `3` | Row budget on ultra-narrow mobile terminals (`<46c`) |
| `--lang` | `en` \| `zh` | Switch statusline, config card, and board labels (English / 简体中文) |
| `--json` / `--reset` | flags | Emit raw normalized JSON (`--show` forces card) / restore all defaults |

---

## 4. Silent-When-Healthy Threshold Quick-Reference

Every module stays calm and compact when healthy, surfacing countdowns or warning badges only when action is needed:

| Module | Healthy (Silent) | Warning (Amber) | Alert (Red) |
| :--- | :--- | :--- | :--- |
| **Effective Context** | `<75%` of auto-compact ceiling (`67%`) | `≥75%` or `>200k` tokens (`!200k`) | `≥90%`, or `≥75%` with `>200k` |
| **Prompt Cache** | Hit `≥50%` & age `<3m` (`99.2%`) | Age `3–4m` (`TTL` countdown) or hit `<50%` (`low!`) | Age `≥4m` (`cold!`) |
| **Dual-Pool Quota** | `5h ≥40%` (untouched inactive `100%` folds to `Full`) | `5h <40%` or burn pace `>1.05×` (`↑~ETA!`) | `5h <20%` (`(↻reset)`) or `min <15%` |
| **GCP ADC 60s Rate** | `AGY_ADC_AUTH=1`: `<1M` TPM & `<12` RPM (`ADC:OK`) | `≥1M` TPM or `≥12` RPM (`FAIZ_GCP_*_WARN`) | `≥2M` TPM, `≥20` RPM (`*_ALERT`), or `!ADC` |
| **`alerts.d/*.json`** | `0` lines when empty or expired | `[WARN]` strip (max 1 in bar, 3 in `board`) | `[ALERT]` or stale `_watchdog.json` (`priority=0`) |

---

## 5. Quick Start & Development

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
faiz-statusline setup                   # Interactive configurator (or: config -i)
faiz-statusline render --demo --width 38,50,76,138
faiz-statusline board -r
faiz-statusline config --preset pills   # or: --preset stream
```

### Development & Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
./.agents/verify/smoke.sh
```

## License

[MIT](LICENSE)
