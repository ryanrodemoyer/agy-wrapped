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
  - **Unlockable Badges** (14 criteria-based badges) + **Top Languages** pill + **CLI vs. Desktop split**
  - **Active Days** & **Longest Streak**
  - Real **Orbit Activity Heatmap** (automatically condenses to Jun–Dec when **Model Mix** data is available, otherwise shows full Jan–Dec)
  - **Model Mix** breakdown (when per-turn model logs are present)
  - Real **24-hour Peak Flow Radial Clock** (local timezone)
  - **Tokens** (input, output, and prompt-cache hit rate), **Tool Calls**, **Files Shaped**, and **Top Skill**

## Unlockable Badges

| Badge | Criteria |
| :--- | :--- |
| `⌘ Terminal Alchemist` | `run_command` ≥ 30% of tool calls (and ≥ 100 commands) |
| `✦ Token Titan` | ≥ 100M total tokens processed |
| `☾ Midnight Architect` | ≥ 40% of activity between 9 PM and 5 AM local time |
| `⚡ Weekend Builder` | ≥ 35% of activity on weekends (and ≥ 4 active days) |
| `◈ Swarm Commander` | ≥ 20 subagents spawned (or ≥ 10 at ≥ 25% of sessions) |
| `▲ Velocity Shipper` | File edits/writes ≥ 22% of tool calls (and ≥ 100 edits) |
| `◎ Browser Whisperer` | ≥ 50 browser / Chrome DevTools calls |
| `∞ Cache Master` | ≥ 85% prompt cache hit rate (with ≥ 10M tokens) |
| `◉ Deep Thinker` | ≥ 1,000 thinking turns |
| `⇄ Dual-Surface` | Active in both `agy` CLI and Desktop (≥ 20% each) |
| `◩ Visual Thinker` | ≥ 50 image / screenshot turns shared |
| `♡ Polite Pilot` | ≥ 50 polite prompts (*please / thanks*), or ≥ 15% politeness rate |
| `¶ Spec Writer` | Average prompt length ≥ 300 characters (with ≥ 50 prompts) |
| `❖ Polyglot` | Edited ≥ 4 distinct programming languages |
| `✦ First Orbit` | Starter badge before unlocking any of the above |
