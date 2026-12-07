# Antigravity Wrapped (`/wrapped`)

A 100% local, zero-backend, deterministic **Antigravity Wrapped** skill that works across both **Antigravity Desktop** and **`agy` CLI** to generate one cohesive, share-ready Editorial Bento PNG.

## Install

Install globally for Antigravity Desktop and `agy` CLI via `npx skills`:

```bash
npx skills add ryanrodemoyer/agy-wrapped -g
```

## Usage

Invoke `/wrapped` inside Antigravity Desktop or `agy` CLI (defaults to the current year, or specify `/wrapped 2025` / `/wrapped all`), or run the script directly:

```bash
python3 scripts/wrapped.py --year 2026 --output ./antigravity-wrapped-2026.png
```

### CLI Options
- `--year <YYYY|all>`: Target year or `all` for all-time (default: current year)
- `--output <path>`: Output PNG path (default: `./antigravity-wrapped-<year>.png`)
- `--json`: Also print the computed telemetry JSON
- `--html-only`: Write standalone HTML instead of rendering PNG

## How It Works
- **Unified Desktop + CLI Telemetry**: Scans `~/.gemini/antigravity/`, `~/.gemini/antigravity-cli/`, and `~/.gemini/antigravity-ide/`, deduplicating conversations by ID so nothing is double-counted.
- **100% Local & Private**: Pure Python stdlib (`json`, `sqlite3`, `datetime`). No backend, no telemetry uploads, no fake cross-user percentiles.
- **Cross-Platform (macOS, Linux, Windows)**: Pure Python 3 stdlib (`json`, `sqlite3`, `datetime`). Renders a crisp `3200×1800` (`1600×900 @2x`) PNG using auto-detected headless Chrome, Chromium, Microsoft Edge, or Brave—zero `npm` or `pip` installs required. (Set `ANTIGRAVITY_WRAPPED_BROWSER` if your browser is in a custom path.)
- **What's on the Card**:
  - Deterministic **Flight Archetype** + **CLI vs. Desktop split**
  - **Active Days** & **Longest Streak**
  - Real **365-day Orbit Activity Heatmap**
  - Real **24-hour Peak Flow Radial Clock** (local timezone)
  - **Tokens** (input, output, and prompt-cache hit rate), **Tool Calls**, **Files Shaped**, and **Top Skill**
