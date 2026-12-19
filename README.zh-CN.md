# Faiz StatusLine (`agy statusline`)

[English](README.md) | **简体中文**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776ab.svg)](pyproject.toml)
[![Dependencies: 0](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](pyproject.toml)
[![Version: 0.8.0](https://img.shields.io/badge/version-0.8.0-8ab4f8.svg)](pyproject.toml)

**专为 [Antigravity CLI](https://antigravity.google)（`agy`）打造的零依赖、亚 60ms（`A-Strict` `python3 -S`）TrueColor 双轨微胶囊状态栏与全量数据看板。**

纯 Python 3.12 标准库 · 预编译 `.pyc` 与导入防火墙 · `agy#698` 安全 `1.0s` `select` 读流 · 热路径零额外网络 I/O · `36–300+` 列零溢出几何引擎。

---

## 1. 双预设视觉总览

### 预设 1：`stream` — 无边框遥测流
> `faiz-statusline config --preset stream` · 桌面宽屏（`≥112c`）单行展开，2/3/4 分屏与移动端（`36c+`）自然双行，与 `agy` 原生底栏左右齐平。

![Faiz StatusLine — stream 无边框预设在 138c / 76c / 50c / 38c 宽度下的真实渲染](docs/assets/scheme_stream.png)

### 预设 2：`pills` — 双轨微胶囊（Google Material 3 Dark）
> `faiz-statusline config --preset pills` · 桌面宽屏（`≥126c`）单行呈现，分屏（`46–125c`）双行带呼吸空行，超窄移动端（`<46c`）紧凑双行。

![Faiz StatusLine — pills 微胶囊预设在 138c / 76c / 50c / 38c 宽度下的真实渲染](docs/assets/scheme_pills.png)

---

## 2. 全量遥测数据看板（`board` / `status` / `inspect`）

随时运行 `faiz-statusline board`（别名：`status`、`inspect`）即可按需查看单屏全量数据看板，涵盖订阅双池配额速率/耗尽 ETA、1h/24h 分模型 Token 消耗、活动 `alerts.d` 告警，以及隔离的 GCP ADC（`AGY_ADC_AUTH=1`）60 秒 TPM/RPM 门禁。

```bash
faiz-statusline board              # 秒开缓存看板（自动适配 48–88 列）
faiz-statusline board -r           # 同步调用 `agy usage --json` 刷新后渲染
faiz-statusline status --width 100 # 自定义输出宽度（自动钳位 48..140 列）
faiz-statusline inspect --json     # 输出脱敏结构化 JSON（schema_version=1）
faiz-statusline board --no-color   # 关闭 ANSI 配色，便于日志采集与管道处理
```

![Faiz StatusLine — 订阅模式与 GCP ADC 模式全量遥测看板](docs/assets/board_overview.png)

---

## 3. 后台定制与交互配置（`faiz-statusline setup` / `config`）

直接运行**零依赖交互式配置中心**，支持单键实时切换主题/外观/模块/胶囊配色/中英文，并同步渲染桌面宽屏（`138c`）与分屏（`76c`）实时预览：

```bash
faiz-statusline setup       # 启动零依赖交互配置中心（等价：faiz-statusline config -i）
```

如需命令行单次修改或脚本化调用，`faiz-statusline config` 在交互式终端中展示三层可读配置卡（任意修改后自动附带 `138c` + `76c` 实时预览）；管道输出或 `--json` 时返回标准 JSON：

![Faiz StatusLine — 配置卡、双宽实时预览与 4 套深色主题 76c 对比](docs/assets/custom_themes.png)

| 参数 | 取值 / 默认值 | 说明 |
| :--- | :--- | :--- |
| `-i` / `--interactive` | 开关（或 `faiz-statusline setup`） | 启动零依赖交互配置中心，单键切换并实时双宽预览 |
| `--preset` | `pills` \| `stream` | 一键切换内置方案（`pill_flat`+空行 / 无边框 `stream`） |
| `--theme` | `google` (`gm3`), `google_core`, `google_tonal`, `google_quiet`, `nord`, `tokyo_night`, `catppuccin`, `ansi` | 8 套主题（4 套 Google 官方深色 + 3 套经典 + ANSI16） |
| `--style` | `pill_flat`, `pill_round`, `stream`, `clean`, `outline`, `capsule`, `ghost`, `powerline`, `pill`, `minimal` | 10 种胶囊样式（支持 `--narrow-style` 单独指定窄屏样式） |
| `--icons` | `unicode`（默认）\| `nerd` \| `ascii` | 3 档图标包（`unicode` 严格采用 `eaw=N` 单列字形，杜绝中文终端错位） |
| `--enable` / `--disable` | `context,cache,speed,quota,sessions` | 按需开关任意遥测模块 |
| `--capsule-color` | `KEY=auto\|blue\|green\|yellow\|red\|slate\|muted`（可重复） | 覆盖 `context,cache,speed,gemini,claude,gcp,sessions,agent` 胶囊色 |
| `--clear-colors` | 开关 | 将所有 `--capsule-color` 覆写重置为 `auto` |
| `--color-mode` / `--row-colors` | `semantic` \| `row` · 逗号分隔色板 | 语义状态着色 / 按行统一配色 |
| `--compaction-limit` | 整数 Token（`0` = 自动推断） | 手动覆盖服务端自动压缩有效上限 |
| `--line-gap` | `blank` \| `none` \| `rule` | 分屏双行间的呼吸行模式（空行 / 紧贴 / 分隔线） |
| `--mobile-rows` | `2` \| `3` | 超窄移动终端（`<46c`）的行数预算 |
| `--lang` | `en` \| `zh` | 切换状态栏、配置卡与看板语言（英文 / 简体中文） |
| `--json` / `--reset` | 开关 | 输出原始 JSON（`--show` 强制输出配置卡）/ 恢复全部默认设置 |

---

## 4. 健康静默（Silent-When-Healthy）阈值速查

健康态保持极简克制，仅在临近阈值或需要干预时浮现倒计时与告警徽章：

| 模块 | 健康态（静默） | 预警态（琥珀） | 告警态（红） |
| :--- | :--- | :--- | :--- |
| **有效上下文** | `<75%` 自动压缩上限（如 `67%`） | `≥75%` 或超出 `200k`（`!200k`） | `≥90%`，或 `≥75%` 且 `>200k` |
| **Prompt 缓存** | 命中率 `≥50%` 且冷却 `<3m`（`99.2%`） | 冷却 `3–4m`（`TTL` 倒计时）或 `<50%`（`low!`） | 冷却 `≥4m`（`cold!`） |
| **双池配额** | `5h ≥40%`（未使用的 `100%` 副池折叠为 `满`） | `5h <40%` 或消耗速率 `>1.05×`（`↑~ETA!`） | `5h <20%`（`(↻重置)`）或 `min <15%` |
| **GCP ADC 60s 速率** | `AGY_ADC_AUTH=1`：`<1M` TPM 且 `<12` RPM（`ADC:OK`） | `≥1M` TPM 或 `≥12` RPM（`FAIZ_GCP_*_WARN`） | `≥2M` TPM、`≥20` RPM（`*_ALERT`）或 `!ADC` |
| **`alerts.d/*.json`** | 无告警或全部过期时占 `0` 行 | `[WARN]` 告警条（状态栏最多 1 条，看板最多 3 条） | `[ALERT]` 或 `_watchdog.json` 超时（`priority=0`） |

---

## 5. 快速上手与开发测试

### 一键安装（macOS & Linux）

```bash
curl -fsSL https://faiz-statusline.pages.dev/install.sh | bash -s -- --wire-settings
```

### 从源码安装

```bash
git clone https://github.com/Jamie-z-Jianmin/faiz-statusline.git
cd faiz-statusline
./install.sh --wire-settings

faiz-statusline doctor
faiz-statusline setup                   # 交互式配置中心（等价：config -i）
faiz-statusline render --demo --width 38,50,76,138
faiz-statusline board -r
faiz-statusline config --preset pills   # 或切换：--preset stream
```

### 本地测试与验证

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
./.agents/verify/smoke.sh
```

## 开源协议

[MIT](LICENSE)
