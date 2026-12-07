---
name: wrapped
description: >-
  Generate a shareable, deterministic "Antigravity Wrapped" year-in-review PNG
  dashboard from local Antigravity Desktop and agy CLI history. Use when the
  user invokes /wrapped or asks for their Antigravity Wrapped / year-in-review
  report.
---

# Antigravity Wrapped (`/wrapped`)

Generates a single cohesive, dark-mode Editorial Bento PNG summarizing the
developer's year across **Antigravity Desktop** (`~/.gemini/antigravity/`) and
**`agy` CLI** (`~/.gemini/antigravity-cli/`), 100% locally with zero backend or
external telemetry.

## Procedure

1. Determine the requested timeframe:
   - Default to the current year (e.g., `2026`).
   - If the user asks for a specific year (e.g., `/wrapped 2025`) or all-time
     (`/wrapped all`), pass `--year <YYYY|all>`.

2. Determine the output path:
   - Default to `./antigravity-wrapped-<year>.png` in the current workspace (or
     a user-specified path if they provided one).

3. Run the bundled generator script (zero third-party dependencies; uses Python
   stdlib + local Chrome/Chromium/Edge/Brave on macOS, Linux, and Windows):

   - **macOS / Linux:**
     ```bash
     python3 "<this_skill_dir>/scripts/wrapped.py" \
       --year <YYYY|all> \
       --output "<output_png_path>"
     ```
   - **Windows (PowerShell / cmd):**
     ```powershell
     python "<this_skill_dir>\scripts\wrapped.py" --year <YYYY|all> --output "<output_png_path>"
     ```
     *(If `python` is unavailable on Windows, fall back to `py -3`.)*

   Where `<this_skill_dir>` is the directory containing this `SKILL.md`.

4. Present the result:
   - Share a clickable link to the generated PNG (and in Desktop, inspect or
     embed it if helpful).
   - Keep the summary brief—highlight the user's **Earned Badges**, **Tokens**,
     **Active Days**, **Peak Flow Hour**, and **Tool Calls** directly from the
     script output (never fabricate or modify metrics).
