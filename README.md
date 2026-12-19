# Faiz StatusLine (`faiz-statusline`)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776ab.svg)](pyproject.toml)
[![Dependencies: 0](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](pyproject.toml)

**Zero-dependency, sub-60ms (`A-Strict` `python3 -S`) Geometry-First TrueColor StatusLine for [Antigravity CLI](https://antigravity.google) (`agy`).**

## Highlights

- **Sub-60ms Zero-Dependency `A-Strict` Kernel**: Pure Python 3.12 standard library (0 third-party packages), managed Python symlink (`~/.local/share/faiz-statusline/python3 -S`), precompiled `.pyc`, CI-enforced import firewall, and pure-`os` POSIX double-fork detached refresh (zero `subprocess` import on hot path, zero FD leak).
- **Resilient `stdin` Protocol (`agy#698` Safe)**: 1.0s `select` deadline + immediate early exit as soon as a complete JSON object parses (never hangs on unclosed stdin), plus clean `EPIPE` exit.
- **High-Signal Native Telemetry (Zero Extra Network I/O)**:
  - **Single Effective Context Ceiling**: Infers `agy`'s server auto-compact budget (e.g. 512K) + `>200k` warning badge.
  - **Silent-When-Healthy Inline Quota Pace & Run-Out ETA**: Shows 5h/7d Gemini & 3P quotas with exact precision; highlights active model pool and surfaces `↑~ETA!` only when burn rate exceeds `1.05×` or remaining `<20%`.
  - **Isolated GCP ADC 60s Rate (`AGY_ADC_AUTH=1`)**: Switches Col 4 to multi-process 60s `GCP TPM·RPM·Np`, `!ADC` guard, and GCP 1h/24h burn without touching subscription probes.
  - **Pure `stdin` Approval & Orchestrator Badges**: Surfaces waiting-approval/error alerts and Orchestrator state directly from `stdin`.
  - **Extensible Read-Only `alerts.d/*.json` Slot**: Zero lines when healthy; renders at most 1 compact alert strip when external tools drop JSON alert cards (with optional `_watchdog.json` dead-man's switch).
- **Accessible Themes & Continuous Responsive Grid (`36–300+` cols)**: `outline`, `capsule`, `ghost`, `powerline`, `pill`, `minimal` styles; `google`, `nord`, `tokyo_night`, `catppuccin`, and terminal-inherited **`ansi`** theme with symbol-redundant warnings (`!`/`▲`/`↑`).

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
faiz-statusline render --demo --width 60,80,140
faiz-statusline config --show
```

## Development & Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
./.agents/verify/smoke.sh
```

## License

[MIT](LICENSE)
