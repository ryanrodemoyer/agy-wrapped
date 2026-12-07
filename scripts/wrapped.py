#!/usr/bin/env python3
"""
Antigravity Wrapped (/wrapped) — Local, zero-backend, deterministic PNG generator.

Scans Antigravity Desktop (~/.gemini/antigravity), agy CLI (~/.gemini/antigravity-cli),
and Antigravity IDE (~/.gemini/antigravity-ide), deduplicates conversations by ID,
computes unified year-in-review telemetry, and renders a dark-mode Editorial Bento PNG.
"""

from __future__ import annotations

import argparse
import calendar
import datetime as dt
import html
import json
import math
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


KNOWN_SLASH_COMMANDS = {
    "/goal", "/plan", "/boost", "/swarm", "/browser", "/schedule",
    "/compact", "/grill-me", "/teamwork", "/learn", "/plugin",
    "/automation", "/wrapped",
}

EDIT_TOOLS = {
    "edit_file", "write_file", "write_to_file",
    "replace_file_content", "multi_replace_file_content",
}

READ_TOOLS = {"read_file", "view_file", "view_file_outline", "view_code_item", "grep_search", "find_by_name", "list_dir"}
SUBAGENT_TOOLS = {"invoke_subagent", "browser_subagent", "swarm"}
BROWSER_TOOLS = {"webview_browser", "browser_subagent"}

EXT_TO_LANG = {
    ".py": "Python",
    ".cs": "C#",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".swift": "Swift",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".kt": "Kotlin",
    ".rb": "Ruby",
    ".php": "PHP",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".hpp": "C++",
    ".c": "C",
    ".h": "C/C++",
    ".sql": "SQL",
    ".sh": "Shell",
    ".zsh": "Shell",
    ".bash": "Shell",
    ".ps1": "PowerShell",
    ".html": "HTML",
    ".css": "CSS",
    ".scss": "CSS",
    ".axaml": "XAML",
    ".xaml": "XAML",
    ".dart": "Dart",
    ".vue": "Vue",
    ".svelte": "Svelte",
    ".r": "R",
    ".scala": "Scala",
    ".ex": "Elixir",
    ".exs": "Elixir",
    ".lua": "Lua",
    ".zig": "Zig",
}


def default_roots() -> list[tuple[str, Path]]:
    gemini_home = Path(os.environ.get("GEMINI_HOME", Path.home() / ".gemini"))
    roots: list[tuple[str, Path]] = []
    if os.environ.get("ANTIGRAVITY_HOME"):
        roots.append(("desktop", Path(os.environ["ANTIGRAVITY_HOME"])))
    roots.extend([
        ("desktop", gemini_home / "antigravity"),
        ("cli", gemini_home / "antigravity-cli"),
        ("ide", gemini_home / "antigravity-ide"),
    ])
    # Deduplicate by resolved path while preserving order
    seen: set[Path] = set()
    unique: list[tuple[str, Path]] = []
    for label, p in roots:
        rp = p.expanduser().resolve()
        if rp not in seen:
            seen.add(rp)
            unique.append((label, rp))
    return unique


def parse_iso_local(ts: str) -> dt.datetime | None:
    if not ts or not isinstance(ts, str):
        return None
    try:
        s = ts.strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        parsed = dt.datetime.fromisoformat(s)
        if parsed.tzinfo is not None:
            return parsed.astimezone()
        return parsed
    except Exception:
        return None


def parse_tool_args(tc: dict[str, Any]) -> dict[str, Any]:
    args = tc.get("arguments")
    if args is None:
        args = tc.get("args")
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except Exception:
            return {}
    return args if isinstance(args, dict) else {}


def unwrap_arg_str(val: Any) -> str:
    """Unwrap Antigravity's occasionally double-JSON-encoded string args (e.g. '"C:\\\\Users\\\\..."')."""
    if not isinstance(val, str):
        return ""
    s = val.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        try:
            decoded = json.loads(s)
            if isinstance(decoded, str):
                s = decoded
        except Exception:
            s = s[1:-1]
    return s


def extract_skill_from_path(raw_path: Any) -> str | None:
    p = unwrap_arg_str(raw_path)
    if not p:
        return None
    norm = re.sub(r"[/\\]+", "/", p).strip()
    # Match .../skills/<name>/SKILL.md or any .../<name>/SKILL.md
    m = re.search(r"/skills/([^/]+)/SKILL\.md(?:\b|$)", norm, re.IGNORECASE)
    if m:
        return m.group(1)
    m2 = re.search(r"/([^/]+)/SKILL\.md(?:\b|$)", norm, re.IGNORECASE)
    if m2 and m2.group(1).lower() not in ("skills", ".agents", ".agent", "config"):
        return m2.group(1)
    return None


def count_lines_and_file(tool_name: str, args: dict[str, Any]) -> tuple[int, str | None]:
    file_path = args.get("Path") or args.get("TargetFile") or args.get("path")
    file_str = unwrap_arg_str(file_path) or None
    lines = 0

    if tool_name == "write_file":
        content = args.get("Content") or ""
        if isinstance(content, str) and content:
            lines = content.count("\n") + 1
    elif tool_name == "write_to_file":
        content = args.get("CodeContent") or ""
        if isinstance(content, str) and content:
            lines = content.count("\n") + 1
    elif tool_name == "edit_file":
        repl = args.get("Replacement")
        if isinstance(repl, str) and repl:
            lines += repl.count("\n") + 1
        edits = args.get("Edits")
        if isinstance(edits, list):
            for e in edits:
                if isinstance(e, dict) and isinstance(e.get("Replacement"), str):
                    lines += e["Replacement"].count("\n") + 1
    elif tool_name == "replace_file_content":
        repl = args.get("ReplacementContent") or ""
        if isinstance(repl, str) and repl:
            lines = repl.count("\n") + 1
    elif tool_name == "multi_replace_file_content":
        chunks = args.get("ReplacementChunks")
        if isinstance(chunks, list):
            for ch in chunks:
                if isinstance(ch, dict) and isinstance(ch.get("ReplacementContent"), str):
                    lines += ch["ReplacementContent"].count("\n") + 1

    return lines, file_str


def collect_data(roots: list[tuple[str, Path]], target_year: int | None) -> dict[str, Any]:
    # Deduplicate conversations across roots by conversation_id
    # Prefer the copy with the larger transcript file if somehow duplicated.
    conv_files: dict[str, tuple[str, Path, int]] = {}
    parent_map: dict[str, str] = {}

    for surface, root in roots:
        if not root.exists():
            continue

        db_path = root / "conversation_summaries.db"
        if db_path.exists():
            try:
                db_uri = f"{db_path.resolve().as_uri()}?mode=ro"
                con = sqlite3.connect(db_uri, uri=True)
                for cid, pid in con.execute("SELECT conversation_id, parent_id FROM conversation_parents"):
                    if cid and pid:
                        parent_map[cid] = pid
                con.close()
            except Exception:
                pass

        for fpath in root.glob("brain/*/.system_generated/logs/transcript.jsonl"):
            try:
                cid = fpath.parents[2].name
                size = fpath.stat().st_size
            except Exception:
                continue
            prev = conv_files.get(cid)
            if prev is None or size > prev[2]:
                conv_files[cid] = (surface, fpath, size)

    daily_events: Counter[str] = Counter()
    hourly_events: Counter[int] = Counter()
    surface_sessions: Counter[str] = Counter()
    tool_counts: Counter[str] = Counter()
    skill_counts: Counter[str] = Counter()
    slash_counts: Counter[str] = Counter()
    mcp_counts: Counter[str] = Counter()
    model_counts: Counter[str] = Counter()
    lang_counts: Counter[str] = Counter()
    unique_files: set[str] = set()

    total_sessions = 0
    total_prompts = 0
    total_prompt_chars = 0
    polite_prompts = 0
    media_turns = 0
    total_thinking = 0
    total_tool_calls = 0
    total_lines_shaped = 0
    subagent_calls = 0
    subagent_child_sessions = 0
    artifacts_created = 0
    longest_session_secs = 0
    total_active_secs = 0
    after_hours_events = 0
    weekend_events = 0
    input_tokens = 0
    output_tokens = 0
    cache_read_tokens = 0
    sessions_with_tokens = 0

    for cid, (surface, fpath, _size) in conv_files.items():
        session_timestamps: list[dt.datetime] = []
        session_in_year = False
        session_has_tokens = False

        try:
            fh = fpath.open("r", encoding="utf-8", errors="replace")
        except Exception:
            continue

        with fh:
            for line in fh:
                if not line.strip():
                    continue
                try:
                    ev = json.loads(line)
                except Exception:
                    continue

                ts = parse_iso_local(ev.get("created_at"))
                if ts is not None:
                    if target_year is not None and ts.year != target_year:
                        continue
                    session_in_year = True
                    session_timestamps.append(ts)
                    day_key = ts.strftime("%Y-%m-%d")
                    ev_type = ev.get("type")

                    # Weight user inputs and tool calls for real activity density
                    weight = 0
                    if ev_type == "USER_INPUT":
                        weight = 2
                    elif ev.get("tool_calls"):
                        weight = len(ev.get("tool_calls") or [])
                    elif ev_type == "PLANNER_RESPONSE":
                        weight = 1

                    if weight > 0:
                        daily_events[day_key] += weight
                        hourly_events[ts.hour] += weight
                        if ts.hour >= 21 or ts.hour < 5:
                            after_hours_events += weight
                        if ts.weekday() >= 5:
                            weekend_events += weight
                else:
                    if target_year is not None and not session_in_year:
                        continue

                ev_type = ev.get("type")
                if ev_type == "USER_INPUT":
                    total_prompts += 1
                    content = str(ev.get("content") or "").strip()
                    if content:
                        total_prompt_chars += len(content)
                        if re.search(r"\b(please|thanks|thank you|thx)\b", content, re.IGNORECASE):
                            polite_prompts += 1
                    first_tok = content.split()[0].lower() if content else ""
                    if first_tok in KNOWN_SLASH_COMMANDS:
                        slash_counts[first_tok] += 1

                if ev.get("media"):
                    media_turns += 1

                if ev.get("thinking"):
                    total_thinking += 1

                model_name = ev.get("model")
                if isinstance(model_name, str) and model_name.strip():
                    model_counts[model_name.strip()] += 1

                it = ev.get("input_tokens")
                ot = ev.get("output_tokens")
                ct = ev.get("cache_read_tokens")
                if it is not None or ot is not None or ct is not None:
                    session_has_tokens = True
                    try:
                        input_tokens += int(it or 0)
                        output_tokens += int(ot or 0)
                        cache_read_tokens += int(ct or 0)
                    except (TypeError, ValueError):
                        pass

                for tc in (ev.get("tool_calls") or []):
                    if not isinstance(tc, dict):
                        continue
                    name = tc.get("name") or tc.get("tool_name")
                    if not name:
                        continue
                    total_tool_calls += 1
                    tool_counts[name] += 1
                    args = parse_tool_args(tc)

                    if name in SUBAGENT_TOOLS:
                        subagent_calls += 1
                    if name.startswith("mcp_"):
                        parts = name.split("_")
                        server = parts[1] if len(parts) > 1 else name
                        mcp_counts[server] += 1

                    if name in EDIT_TOOLS:
                        lines, file_str = count_lines_and_file(name, args)
                        total_lines_shaped += lines
                        if file_str:
                            unique_files.add(file_str)
                            ext = Path(file_str.replace("\\", "/")).suffix.lower()
                            lang = EXT_TO_LANG.get(ext)
                            if lang:
                                lang_counts[lang] += 1

                    if name in ("read_file", "view_file"):
                        raw_p = args.get("Path") or args.get("AbsolutePath") or args.get("path") or ""
                        sk_name = extract_skill_from_path(raw_p)
                        if sk_name:
                            skill_counts[sk_name] += 1

        if session_in_year:
            total_sessions += 1
            surface_sessions[surface] += 1
            if session_has_tokens:
                sessions_with_tokens += 1
            if cid in parent_map:
                subagent_child_sessions += 1

            # Count markdown artifacts in brain/<cid>/
            brain_dir = fpath.parents[2]
            try:
                artifacts_created += sum(1 for p in brain_dir.glob("*.md") if p.is_file())
            except Exception:
                pass

            # Session duration using active gaps <= 25 min so idle tabs don't inflate duration
            if len(session_timestamps) >= 2:
                session_timestamps.sort()
                active_dur = 0
                for a, b in zip(session_timestamps, session_timestamps[1:]):
                    gap = (b - a).total_seconds()
                    if 0 < gap <= 1500:
                        active_dur += gap
                total_active_secs += active_dur
                if active_dur > longest_session_secs:
                    longest_session_secs = active_dur

    # Compute streaks
    active_dates = sorted(dt.date.fromisoformat(d) for d in daily_events.keys())
    active_days = len(active_dates)
    longest_streak = 0
    cur_streak = 0
    prev_day: dt.date | None = None
    for d in active_dates:
        if prev_day is not None and (d - prev_day).days == 1:
            cur_streak += 1
        else:
            cur_streak = 1
        if cur_streak > longest_streak:
            longest_streak = cur_streak
        prev_day = d

    # Peak hour
    peak_hour = max(hourly_events.items(), key=lambda kv: kv[1])[0] if hourly_events else 14
    total_weighted = sum(hourly_events.values()) or 1
    after_hours_pct = round(100 * after_hours_events / total_weighted)
    weekend_pct = round(100 * weekend_events / total_weighted)

    # Top skills breakdown (top 3 skills; fallback to top 3 slash commands or top 3 tools)
    skill_board_title = "TOP TOOLS"
    skill_board_total = total_tool_calls
    skill_board_unit = "calls"
    skill_board_items: list[dict[str, Any]] = []
    if skill_counts:
        skill_board_title = "TOP SKILLS"
        skill_board_total = sum(skill_counts.values())
        skill_board_unit = "runs"
        skill_board_items = [{"name": k, "count": v} for k, v in skill_counts.most_common(3)]
    elif slash_counts:
        skill_board_title = "TOP COMMANDS"
        skill_board_total = sum(slash_counts.values())
        skill_board_unit = "runs"
        skill_board_items = [{"name": k, "count": v} for k, v in slash_counts.most_common(3)]
    elif tool_counts:
        skill_board_title = "TOP TOOLS"
        skill_board_total = total_tool_calls
        skill_board_unit = "calls"
        skill_board_items = [{"name": k, "count": v} for k, v in tool_counts.most_common(3)]

    # Deterministic Unlockable Badges (anyone earns every badge whose criteria they meet)
    cmd_calls = tool_counts["run_command"]
    edit_calls = sum(tool_counts[t] for t in EDIT_TOOLS)
    browser_calls = sum(tool_counts[t] for t in BROWSER_TOOLS) + sum(v for k, v in tool_counts.items() if "chrome" in k)
    subagents_total = max(subagent_calls, subagent_child_sessions)

    denom = max(total_tool_calls, 1)
    cmd_ratio = cmd_calls / denom
    edit_ratio = edit_calls / denom
    total_tokens = input_tokens + output_tokens + cache_read_tokens
    cache_hit_pct = round(100 * cache_read_tokens / max(input_tokens + cache_read_tokens, 1)) if total_tokens > 0 else 0

    cli_n = surface_sessions["cli"]
    desk_n = surface_sessions["desktop"] + surface_sessions["ide"]
    total_surf = max(cli_n + desk_n, 1)
    cli_pct = round(100 * cli_n / total_surf) if cli_n > 0 else 0
    desk_pct = (100 - cli_pct) if (cli_n > 0 and desk_n > 0) else (100 if desk_n > 0 else 0)

    badges: list[dict[str, str]] = []
    if cmd_calls >= 100 and cmd_ratio >= 0.30:
        badges.append({"name": "Terminal Alchemist", "icon": "⌘", "tone": "cyan"})
    if total_tokens >= 100_000_000:
        badges.append({"name": "Token Titan", "icon": "✦", "tone": "violet"})
    if after_hours_pct >= 40:
        badges.append({"name": "Midnight Architect", "icon": "☾", "tone": "indigo"})
    if weekend_pct >= 35 and active_days >= 4:
        badges.append({"name": "Weekend Builder", "icon": "⚡", "tone": "amber"})
    if subagents_total >= 20 or (subagents_total >= 10 and subagents_total / max(total_sessions, 1) >= 0.25):
        badges.append({"name": "Swarm Commander", "icon": "◈", "tone": "fuchsia"})
    if edit_calls >= 100 and edit_ratio >= 0.22:
        badges.append({"name": "Velocity Shipper", "icon": "▲", "tone": "lime"})
    if browser_calls >= 50:
        badges.append({"name": "Browser Whisperer", "icon": "◎", "tone": "sky"})
    if total_tokens >= 10_000_000 and cache_hit_pct >= 85:
        badges.append({"name": "Cache Master", "icon": "∞", "tone": "emerald"})
    if total_thinking >= 1000:
        badges.append({"name": "Deep Thinker", "icon": "◉", "tone": "purple"})
    if cli_n > 0 and desk_n > 0 and min(cli_pct, desk_pct) >= 20:
        badges.append({"name": "Dual-Surface", "icon": "⇄", "tone": "teal"})
    if media_turns >= 50:
        badges.append({"name": "Visual Thinker", "icon": "◩", "tone": "orange"})
    if polite_prompts >= 50 or (total_prompts >= 40 and polite_prompts / max(total_prompts, 1) >= 0.15):
        badges.append({"name": "Polite Pilot", "icon": "♡", "tone": "rose"})
    avg_prompt_chars = round(total_prompt_chars / max(total_prompts, 1)) if total_prompts > 0 else 0
    if total_prompts >= 50 and avg_prompt_chars >= 300:
        badges.append({"name": "Spec Writer", "icon": "¶", "tone": "blue"})
    if len(lang_counts) >= 4:
        badges.append({"name": "Polyglot", "icon": "❖", "tone": "pink"})

    if not badges:
        badges.append({"name": "First Orbit", "icon": "✦", "tone": "cyan"})

    top_languages = [lang for lang, _ in lang_counts.most_common(3)]

    # Surface split label
    if cli_n > 0 and desk_n > 0:
        surface_badge = f"CLI {cli_pct}% • Desktop {desk_pct}%"
    elif cli_n > 0:
        surface_badge = "agy CLI"
    elif desk_n > 0:
        surface_badge = "Antigravity Desktop"
    else:
        surface_badge = "Local Orbit"

    # Determine display year
    if target_year is not None:
        display_year = target_year
    elif active_dates:
        display_year = active_dates[-1].year
    else:
        display_year = dt.date.today().year

    # Model usage breakdown (top 4 models with percentages)
    total_model_turns = sum(model_counts.values())
    model_breakdown: list[dict[str, Any]] = []
    if total_model_turns > 0:
        top_models = model_counts.most_common(4)
        shown_turns = sum(c for _, c in top_models)
        for m_raw, cnt in top_models:
            pct = max(1, round(100 * cnt / total_model_turns))
            model_breakdown.append({
                "raw": m_raw,
                "label": format_model_name(m_raw),
                "turns": cnt,
                "pct": pct,
            })
        rem = total_model_turns - shown_turns
        if rem > 0 and len(model_breakdown) == 4:
            # Replace 4th slot with "Other" only if there are 5+ distinct models
            if len(model_counts) > 4:
                rem_total = total_model_turns - sum(c for _, c in top_models[:3])
                model_breakdown = model_breakdown[:3]
                model_breakdown.append({
                    "raw": "other",
                    "label": "Other Models",
                    "turns": rem_total,
                    "pct": max(1, round(100 * rem_total / total_model_turns)),
                })

    return {
        "year": display_year,
        "all_time": target_year is None,
        "badges": badges,
        "surface_badge": surface_badge,
        "surface_sessions": dict(surface_sessions),
        "total_sessions": total_sessions,
        "total_prompts": total_prompts,
        "total_thinking": total_thinking,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cache_read_tokens": cache_read_tokens,
        "total_tokens": total_tokens,
        "cache_hit_pct": cache_hit_pct,
        "sessions_with_tokens": sessions_with_tokens,
        "total_tool_calls": total_tool_calls,
        "command_calls": cmd_calls,
        "edit_calls": edit_calls,
        "lines_shaped": total_lines_shaped,
        "unique_files": len(unique_files),
        "subagents_run": subagents_total,
        "artifacts_created": artifacts_created,
        "active_days": active_days,
        "longest_streak": longest_streak,
        "longest_session_secs": int(longest_session_secs),
        "total_active_secs": int(total_active_secs),
        "peak_hour": peak_hour,
        "after_hours_pct": after_hours_pct,
        "weekend_pct": weekend_pct,
        "skill_board_title": skill_board_title,
        "skill_board_total": skill_board_total,
        "skill_board_unit": skill_board_unit,
        "skill_board_items": skill_board_items,
        "daily_events": dict(daily_events),
        "hourly_events": {str(h): hourly_events[h] for h in range(24)},
        "top_tools": tool_counts.most_common(5),
        "top_skills": skill_counts.most_common(5),
        "top_languages": top_languages,
        "media_turns": media_turns,
        "polite_prompts": polite_prompts,
        "avg_prompt_chars": avg_prompt_chars,
        "model_breakdown": model_breakdown,
        "total_model_turns": total_model_turns,
    }


def format_model_name(raw: str) -> str:
    s = raw.strip()
    if s.startswith("models/"):
        s = s[len("models/"):]
    s = re.sub(r"-tiered-", "-", s, flags=re.IGNORECASE)
    # Join hyphenated major-minor versions like 5-5 -> 5.5 or 3-7 -> 3.7
    s = re.sub(r"(?<![0-9])(\d)-(\d)(?![0-9])", r"\1.\2", s)
    parts = [p for p in re.split(r"[-_]+", s) if p]
    out: list[str] = []
    for p in parts:
        pl = p.lower()
        if pl in ("gpt", "o1", "o3", "o4"):
            out.append(p.upper())
        elif re.match(r"^\d+(\.\d+)?$", p):
            out.append(p)
        else:
            out.append(p.capitalize())
    label = " ".join(out)
    return label[:26] + "…" if len(label) > 27 else label


def fmt_compact(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M".rstrip("0").rstrip(".")
    if n >= 10_000:
        return f"{n / 1_000:.1f}K"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return f"{n:,}"


def fmt_hour(h: int) -> str:
    if h == 0:
        return "12 AM"
    if h < 12:
        return f"{h} AM"
    if h == 12:
        return "12 PM"
    return f"{h - 12} PM"


def fmt_duration(secs: int) -> str:
    if secs < 60:
        return f"{secs}s"
    mins = secs // 60
    hrs = mins // 60
    rem = mins % 60
    if hrs > 0:
        return f"{hrs}h {rem}m"
    return f"{mins}m"


def build_heatmap_svg(year: int, daily_events: dict[str, int], start_month: int = 1) -> str:
    # Build contribution grid for `year` from `start_month`..12 (Sunday-start like GitHub)
    start_date = dt.date(year, start_month, 1)
    dec31 = dt.date(year, 12, 31)
    # Shift back to Sunday (weekday(): Mon=0..Sun=6 -> (weekday+1)%7 days since Sun)
    start_sun = start_date - dt.timedelta(days=(start_date.weekday() + 1) % 7)
    total_days = (dec31 - start_sun).days + 1
    cols = math.ceil(total_days / 7)

    vals = [
        v for k, v in daily_events.items()
        if k.startswith(f"{year}-") and v > 0 and dt.date.fromisoformat(k) >= start_date
    ]
    max_val = max(vals) if vals else 1

    # Teal -> Cyan -> Violet progression across the range
    cell = 16 if start_month >= 6 else 13
    gap = 5 if start_month >= 6 else 4
    step = cell + gap
    width = cols * step - gap
    height = 7 * step - gap + 24  # space for month labels

    rects: list[str] = []
    month_labels: list[str] = []
    seen_months: set[int] = set()

    for col in range(cols):
        for row in range(7):
            d = start_sun + dt.timedelta(days=col * 7 + row)
            x = col * step
            y = row * step
            if d < start_date or d > dec31:
                continue

            if d.month not in seen_months and d.day <= 7:
                seen_months.add(d.month)
                mname = calendar.month_abbr[d.month].upper()
                month_labels.append(
                    f'<text x="{x}" y="{7 * step + 16}" fill="#64748B" font-size="11" '
                    f'font-weight="600" letter-spacing="0.06em" font-family="Inter, -apple-system, sans-serif">{mname}</text>'
                )

            count = daily_events.get(d.isoformat(), 0)
            if count <= 0:
                fill = "#171C28"
                opacity = "1"
            else:
                intensity = math.log1p(count) / math.log1p(max_val)
                t = col / max(cols - 1, 1)
                if t < 0.5:
                    u = t * 2
                    r = int(20 + (56 - 20) * u)
                    g = int(184 + (189 - 184) * u)
                    b = int(166 + (248 - 166) * u)
                else:
                    u = (t - 0.5) * 2
                    r = int(56 + (168 - 56) * u)
                    g = int(189 + (85 - 189) * u)
                    b = int(248 + (247 - 248) * u)
                fill = f"rgb({r},{g},{b})"
                opacity = f"{0.28 + 0.72 * intensity:.2f}"

            rects.append(
                f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="3.5" '
                f'fill="{fill}" fill-opacity="{opacity}" />'
            )

    return (
        f'<svg viewBox="0 0 {width} {height}" width="100%" height="100%" '
        f'preserveAspectRatio="xMidYMid meet" xmlns="http://www.w3.org/2000/svg">'
        + "".join(rects)
        + "".join(month_labels)
        + "</svg>"
    )


def build_clock_svg(hourly_events: dict[str, int], peak_hour: int) -> str:
    # 24-hour glowing radial ring (12 AM top, 6 AM right, 12 PM bottom, 6 PM left)
    cx, cy = 110, 110
    r_ring = 70
    r_tick_in = 84
    r_tick_out = 91
    counts = [int(hourly_events.get(str(h), 0)) for h in range(24)]
    max_c = max(counts) if any(counts) else 1

    arcs: list[str] = []
    ticks: list[str] = []

    # Base faint track
    arcs.append(
        f'<circle cx="{cx}" cy="{cy}" r="{r_ring}" fill="none" '
        f'stroke="rgba(148,163,184,0.12)" stroke-width="14" />'
    )

    for h in range(24):
        # Hour 0 at -90 deg (top), clockwise 15 deg per hour
        a0 = math.radians(-90 + h * 15 - 6.2)
        a1 = math.radians(-90 + h * 15 + 6.2)
        x0, y0 = cx + r_ring * math.cos(a0), cy + r_ring * math.sin(a0)
        x1, y1 = cx + r_ring * math.cos(a1), cy + r_ring * math.sin(a1)

        # Tick mark
        at = math.radians(-90 + h * 15)
        is_cardinal = h % 6 == 0
        t_out = r_tick_out + (3 if is_cardinal else 0)
        tx0, ty0 = cx + r_tick_in * math.cos(at), cy + r_tick_in * math.sin(at)
        tx1, ty1 = cx + t_out * math.cos(at), cy + t_out * math.sin(at)
        t_col = "rgba(148,163,184,0.55)" if is_cardinal else "rgba(148,163,184,0.22)"
        ticks.append(
            f'<line x1="{tx0:.1f}" y1="{ty0:.1f}" x2="{tx1:.1f}" y2="{ty1:.1f}" '
            f'stroke="{t_col}" stroke-width="{2 if is_cardinal else 1.2}" stroke-linecap="round" />'
        )

        val = counts[h]
        if val <= 0:
            continue
        norm = math.log1p(val) / math.log1p(max_c)
        # Cyan for peak/late hours, indigo/violet for others
        dist_peak = min(abs(h - peak_hour), 24 - abs(h - peak_hour))
        if dist_peak <= 2:
            stroke = "#22D3EE"
            glow = ' filter="url(#cyanGlow)"' if dist_peak == 0 else ""
            op = 0.55 + 0.45 * norm
        else:
            stroke = "#818CF8"
            glow = ""
            op = 0.18 + 0.62 * norm

        arcs.append(
            f'<path d="M {x0:.2f} {y0:.2f} A {r_ring} {r_ring} 0 0 1 {x1:.2f} {y1:.2f}" '
            f'fill="none" stroke="{stroke}" stroke-opacity="{op:.2f}" '
            f'stroke-width="{12 + 4 * norm:.1f}" stroke-linecap="round"{glow} />'
        )

    peak_txt = html.escape(fmt_hour(peak_hour))
    return f'''<svg viewBox="0 0 220 220" width="184" height="184" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <filter id="cyanGlow" x="-40%" y="-40%" width="180%" height="180%">
      <feGaussianBlur stdDeviation="4.5" result="blur" />
      <feMerge>
        <feMergeNode in="blur" />
        <feMergeNode in="SourceGraphic" />
      </feMerge>
    </filter>
  </defs>
  {"".join(ticks)}
  {"".join(arcs)}
  <text x="{cx}" y="{cy + 6}" text-anchor="middle" fill="#F8FAFC" font-size="24" font-weight="700"
        font-family="Inter, -apple-system, BlinkMacSystemFont, sans-serif">{peak_txt}</text>
</svg>'''


def render_html(data: dict[str, Any]) -> str:
    year_str = "ALL-TIME" if data["all_time"] else str(data["year"])
    title_year = "All-Time" if data["all_time"] else str(data["year"])
    surface_badge = html.escape(data["surface_badge"])

    # Render ALL earned badges cleanly with distinct colors (no "+N more" truncation)
    earned = data.get("badges") or []
    badge_chips: list[str] = []
    for b in earned:
        tone = html.escape(b.get("tone", "cyan"))
        icon = html.escape(b.get("icon", "✦"))
        name = html.escape(b.get("name", ""))
        badge_chips.append(f'<span class="badge badge-{tone}"><span class="badge-ico">{icon}</span>{name}</span>')
    badges_html = "".join(badge_chips)

    top_langs = data.get("top_languages") or []
    lang_pill_html = (
        f'<span class="lang-pill"><span class="lang-ico">&lt;/&gt;</span>{" · ".join(html.escape(l) for l in top_langs)}</span>'
        if top_langs
        else ""
    )

    active_days = f'{data["active_days"]}'
    streak = data["longest_streak"]
    streak_label = f"{streak}-Day Longest Streak" if streak > 0 else "Just Liftoff"

    sessions = data["total_sessions"]
    prompts = data["total_prompts"]
    tool_calls_fmt = fmt_compact(data["total_tool_calls"])
    cmd_fmt = fmt_compact(data["command_calls"])
    lines_fmt = fmt_compact(data["lines_shaped"])
    files_fmt = f'{data["unique_files"]:,}'
    subagents = data["subagents_run"]
    peak_label = fmt_hour(data["peak_hour"])
    orbit_hrs = fmt_duration(data["total_active_secs"])

    sb_title = html.escape(data.get("skill_board_title", "TOP SKILLS"))
    sb_total = data.get("skill_board_total", 0)
    sb_unit = html.escape(data.get("skill_board_unit", "runs"))
    sb_items = data.get("skill_board_items") or []
    sb_max = max((it["count"] for it in sb_items), default=1)
    sb_colors = ["#FBBF24", "#F59E0B", "#D97706"]
    sb_rows: list[str] = []
    for idx, it in enumerate(sb_items):
        nm = html.escape(it["name"])
        cnt = it["count"]
        bar_w = max(8, round(100 * cnt / max(sb_max, 1)))
        col = sb_colors[idx % len(sb_colors)]
        sb_rows.append(
            f'<div class="skill-row">'
            f'  <div class="skill-top">'
            f'    <span class="skill-name"><span class="skill-rank">0{idx + 1}</span>{nm}</span>'
            f'    <span class="skill-cnt">{cnt:,}</span>'
            f'  </div>'
            f'  <div class="skill-track">'
            f'    <div class="skill-fill" style="width:{bar_w}%; background:{col};"></div>'
            f'  </div>'
            f'</div>'
        )
    skill_board_html = "".join(sb_rows) or '<div class="stat-sub">No skill activity yet</div>'

    # Card 0 (Tokens): show exact total tokens if logged, else fall back to Prompts Sent
    if data["total_tokens"] > 0:
        tok_val = fmt_compact(data["total_tokens"])
        tok_label = "TOKENS"
        tok_sub = f'{fmt_compact(data["input_tokens"])} in • {fmt_compact(data["output_tokens"])} out • {data["cache_hit_pct"]}% cached'
    else:
        tok_val = fmt_compact(prompts)
        tok_label = "PROMPTS SENT"
        tok_sub = f'{data["total_thinking"]:,} thinking turns'

    # Card 2: Exact files shaped (never undercounted by compact transcript truncation)
    if data["unique_files"] > 0:
        card2_val = fmt_compact(data["unique_files"])
        card2_label = "FILES SHAPED"
        card2_sub = f'{data["edit_calls"]:,} edits • {subagents} subagents'
    else:
        card2_val = str(subagents)
        card2_label = "SUBAGENTS RUN"
        card2_sub = f'{data["artifacts_created"]} artifacts • {prompts:,} prompts'

    models = data.get("model_breakdown") or []
    has_models = len(models) > 0
    heatmap_svg = build_heatmap_svg(data["year"], data["daily_events"], start_month=6 if has_models else 1)
    heatmap_title = f"ORBIT ACTIVITY • JUN–DEC {year_str}" if has_models else f"ORBIT ACTIVITY {year_str}"
    clock_svg = build_clock_svg(data["hourly_events"], data["peak_hour"])

    bar_colors = ["#22D3EE", "#818CF8", "#A855F7", "#F59E0B"]
    model_rows_html: list[str] = []
    for idx, m in enumerate(models):
        col = bar_colors[idx % len(bar_colors)]
        lbl = html.escape(m["label"])
        pct = m["pct"]
        turns = m["turns"]
        bar_w = max(6, min(100, pct))
        model_rows_html.append(
            f'<div class="model-item">'
            f'  <div class="model-top">'
            f'    <span class="model-name">{lbl}</span>'
            f'    <span class="model-pct">{pct}%</span>'
            f'  </div>'
            f'  <div class="model-track">'
            f'    <div class="model-fill" style="width:{bar_w}%; background:{col};"></div>'
            f'  </div>'
            f'  <div class="model-turns">{turns:,} turns</div>'
            f'</div>'
        )

    model_card_html = (
        f'''      <div class="card card-cyan model-card">
        <div class="card-header">
          <div class="card-label">MODEL MIX</div>
          <div class="card-meta">{data.get("total_model_turns", 0):,} turns</div>
        </div>
        <div class="model-list">
          {"".join(model_rows_html)}
        </div>
      </div>'''
        if has_models
        else ""
    )
    mid_row_class = "row row-mid row-mid-3" if has_models else "row row-mid"

    return f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=1600, initial-scale=1.0" />
<title>Antigravity Wrapped {title_year}</title>
<style>
  * {{
    box-sizing: border-box;
    margin: 0;
    padding: 0;
  }}
  html, body {{
    width: 1600px;
    height: 900px;
    overflow: hidden;
    background: #07090E;
    color: #F8FAFC;
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Inter", "Segoe UI", Roboto, "Noto Sans", "Liberation Sans", "DejaVu Sans", sans-serif;
    -webkit-font-smoothing: antialiased;
  }}
  .canvas {{
    position: relative;
    width: 1600px;
    height: 900px;
    padding: 36px 40px 28px 40px;
    display: flex;
    flex-direction: column;
    gap: 20px;
    background:
      radial-gradient(680px 380px at 18% 12%, rgba(34, 211, 238, 0.14), transparent 70%),
      radial-gradient(560px 340px at 88% 14%, rgba(251, 191, 36, 0.10), transparent 70%),
      radial-gradient(620px 380px at 52% 96%, rgba(139, 92, 246, 0.14), transparent 70%),
      #07090E;
  }}
  .row {{
    display: grid;
    gap: 20px;
  }}
  .row-top {{
    grid-template-columns: 1fr 370px;
    height: 236px;
  }}
  .row-mid {{
    grid-template-columns: 1fr 370px;
    height: 342px;
  }}
  .row-mid-3 {{
    grid-template-columns: 1fr 390px 330px;
  }}
  .row-bot {{
    grid-template-columns: repeat(4, 1fr);
    height: 202px;
  }}
  .card {{
    position: relative;
    border-radius: 24px;
    background: linear-gradient(180deg, rgba(20, 25, 38, 0.82) 0%, rgba(13, 16, 25, 0.92) 100%);
    border: 1px solid rgba(255, 255, 255, 0.085);
    box-shadow:
      inset 0 1px 0 rgba(255, 255, 255, 0.07),
      0 20px 50px rgba(0, 0, 0, 0.45);
    overflow: hidden;
  }}
  .card-cyan::before {{
    content: "";
    position: absolute;
    inset: 0;
    background: radial-gradient(420px 220px at 20% 0%, rgba(34, 211, 238, 0.14), transparent 72%);
    pointer-events: none;
  }}
  .card-amber::before {{
    content: "";
    position: absolute;
    inset: 0;
    background: radial-gradient(320px 200px at 50% 0%, rgba(251, 191, 36, 0.13), transparent 72%);
    pointer-events: none;
  }}
  .card-violet::before {{
    content: "";
    position: absolute;
    inset: 0;
    background: radial-gradient(380px 220px at 50% 100%, rgba(139, 92, 246, 0.16), transparent 72%);
    pointer-events: none;
  }}

  /* Hero card */
  .hero {{
    display: flex;
    align-items: center;
    padding: 0 34px;
    gap: 28px;
  }}
  .logo-wrap {{
    flex: 0 0 110px;
    height: 110px;
    display: flex;
    align-items: center;
    justify-content: center;
  }}
  .hero-text {{
    display: flex;
    flex-direction: column;
    gap: 9px;
    min-width: 0;
  }}
  .hero-title {{
    font-size: 48px;
    font-weight: 800;
    letter-spacing: -0.03em;
    line-height: 1.04;
    color: #F8FAFC;
  }}
  .hero-meta {{
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 10px;
    font-size: 16px;
    font-weight: 500;
    letter-spacing: 0.01em;
    color: #94A3B8;
  }}
  .hero-meta strong {{
    color: #E2E8F0;
    font-weight: 600;
  }}
  .lang-pill {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 3px 11px;
    border-radius: 999px;
    font-size: 13px;
    font-weight: 600;
    background: rgba(148, 163, 184, 0.11);
    border: 1px solid rgba(148, 163, 184, 0.24);
    color: #E2E8F0;
  }}
  .lang-ico {{
    font-family: "SF Mono", "JetBrains Mono", "Cascadia Code", Consolas, monospace;
    font-size: 11.5px;
    color: #67E8F9;
  }}
  .badge-row {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    margin-top: 2px;
  }}
  .badge {{
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 4.5px 10px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 600;
    letter-spacing: 0.01em;
    border: 1px solid rgba(255, 255, 255, 0.10);
    background: rgba(255, 255, 255, 0.05);
    color: #E2E8F0;
    white-space: nowrap;
  }}
  .badge-ico {{
    font-size: 11.5px;
    opacity: 0.9;
  }}
  .badge-cyan {{ background: rgba(34, 211, 238, 0.11); border-color: rgba(34, 211, 238, 0.28); color: #A5F3FC; }}
  .badge-violet {{ background: rgba(139, 92, 246, 0.13); border-color: rgba(139, 92, 246, 0.30); color: #DDD6FE; }}
  .badge-indigo {{ background: rgba(99, 102, 241, 0.13); border-color: rgba(99, 102, 241, 0.30); color: #C7D2FE; }}
  .badge-amber {{ background: rgba(251, 191, 36, 0.11); border-color: rgba(251, 191, 36, 0.28); color: #FDE68A; }}
  .badge-fuchsia {{ background: rgba(217, 70, 239, 0.12); border-color: rgba(217, 70, 239, 0.28); color: #F5D0FE; }}
  .badge-lime {{ background: rgba(132, 204, 22, 0.11); border-color: rgba(132, 204, 22, 0.28); color: #D9F99D; }}
  .badge-sky {{ background: rgba(56, 189, 248, 0.11); border-color: rgba(56, 189, 248, 0.28); color: #BAE6FD; }}
  .badge-emerald {{ background: rgba(16, 185, 129, 0.11); border-color: rgba(16, 185, 129, 0.28); color: #A7F3D0; }}
  .badge-purple {{ background: rgba(168, 85, 247, 0.13); border-color: rgba(168, 85, 247, 0.30); color: #E9D5FF; }}
  .badge-teal {{ background: rgba(20, 184, 166, 0.11); border-color: rgba(20, 184, 166, 0.28); color: #99F6E4; }}
  .badge-orange {{ background: rgba(249, 115, 22, 0.12); border-color: rgba(249, 115, 22, 0.30); color: #FED7AA; }}
  .badge-rose {{ background: rgba(244, 63, 94, 0.12); border-color: rgba(244, 63, 94, 0.30); color: #FECDD3; }}
  .badge-blue {{ background: rgba(59, 130, 246, 0.12); border-color: rgba(59, 130, 246, 0.30); color: #BFDBFE; }}
  .badge-pink {{ background: rgba(236, 72, 153, 0.12); border-color: rgba(236, 72, 153, 0.30); color: #FBCFE8; }}

  /* Active Days card */
  .days-card {{
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 6px;
    padding: 20px;
  }}
  .big-num {{
    font-size: 72px;
    font-weight: 800;
    letter-spacing: -0.035em;
    line-height: 1;
    color: #F8FAFC;
    font-variant-numeric: tabular-nums;
  }}
  .kicker {{
    font-size: 16px;
    font-weight: 600;
    letter-spacing: 0.14em;
    color: #94A3B8;
    text-transform: uppercase;
  }}
  .streak-pill {{
    margin-top: 8px;
    padding: 6px 16px;
    border-radius: 999px;
    font-size: 15px;
    font-weight: 600;
    background: rgba(251, 191, 36, 0.11);
    border: 1px solid rgba(251, 191, 36, 0.25);
    color: #FDE68A;
  }}

  /* Heatmap card */
  .heatmap-card {{
    display: flex;
    flex-direction: column;
    padding: 28px 34px 24px 34px;
    gap: 18px;
  }}
  .card-header {{
    display: flex;
    align-items: center;
    justify-content: space-between;
  }}
  .card-label {{
    font-size: 17px;
    font-weight: 600;
    letter-spacing: 0.12em;
    color: #94A3B8;
    text-transform: uppercase;
  }}
  .card-meta {{
    font-size: 15px;
    font-weight: 500;
    color: #64748B;
    letter-spacing: 0.03em;
  }}
  .heatmap-wrap {{
    flex: 1;
    display: flex;
    align-items: center;
    justify-content: center;
  }}

  /* Model Mix card */
  .model-card {{
    display: flex;
    flex-direction: column;
    padding: 26px 28px 22px 28px;
    gap: 16px;
  }}
  .model-list {{
    flex: 1;
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 14px;
  }}
  .model-item {{
    display: flex;
    flex-direction: column;
    gap: 5px;
  }}
  .model-top {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 8px;
  }}
  .model-name {{
    font-size: 14.5px;
    font-weight: 600;
    color: #E2E8F0;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }}
  .model-pct {{
    font-size: 14.5px;
    font-weight: 700;
    color: #F8FAFC;
    font-variant-numeric: tabular-nums;
  }}
  .model-track {{
    width: 100%;
    height: 8px;
    border-radius: 999px;
    background: rgba(148, 163, 184, 0.14);
    overflow: hidden;
  }}
  .model-fill {{
    height: 100%;
    border-radius: 999px;
  }}
  .model-turns {{
    font-size: 11.5px;
    color: #64748B;
  }}

  /* Clock card */
  .clock-card {{
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 16px;
    padding: 24px;
  }}
  .clock-label {{
    font-size: 18px;
    font-weight: 700;
    letter-spacing: 0.12em;
    color: #CBD5E1;
    text-transform: uppercase;
  }}
  .clock-sub {{
    font-size: 14px;
    color: #64748B;
    margin-top: -10px;
  }}

  /* Bottom stat cards */
  .stat-card {{
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 8px;
    padding: 20px 18px;
  }}
  .stat-val {{
    font-size: 56px;
    font-weight: 800;
    letter-spacing: -0.03em;
    line-height: 1.05;
    color: #F8FAFC;
    font-variant-numeric: tabular-nums;
  }}
  .stat-sub {{
    font-size: 13px;
    font-weight: 500;
    color: #64748B;
    margin-top: 2px;
    text-align: center;
  }}

  /* Mini Top Skills leaderboard card */
  .skills-card {{
    display: flex;
    flex-direction: column;
    padding: 20px 24px 18px 24px;
    gap: 12px;
  }}
  .skills-header {{
    display: flex;
    align-items: center;
    justify-content: space-between;
  }}
  .skills-title {{
    font-size: 13.5px;
    font-weight: 700;
    letter-spacing: 0.12em;
    color: #94A3B8;
    text-transform: uppercase;
  }}
  .skills-meta {{
    font-size: 13px;
    font-weight: 500;
    color: #64748B;
  }}
  .skills-list {{
    flex: 1;
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 11px;
  }}
  .skill-row {{
    display: flex;
    flex-direction: column;
    gap: 5px;
  }}
  .skill-top {{
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 10px;
  }}
  .skill-name {{
    font-size: 13.5px;
    font-weight: 600;
    color: #FEF3C7;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    min-width: 0;
  }}
  .skill-rank {{
    font-size: 11.5px;
    font-weight: 700;
    color: #94A3B8;
    margin-right: 7px;
    font-variant-numeric: tabular-nums;
  }}
  .skill-cnt {{
    font-size: 13.5px;
    font-weight: 700;
    color: #FDE68A;
    font-variant-numeric: tabular-nums;
    flex-shrink: 0;
  }}
  .skill-track {{
    width: 100%;
    height: 6px;
    border-radius: 999px;
    background: rgba(251, 191, 36, 0.12);
    overflow: hidden;
  }}
  .skill-fill {{
    height: 100%;
    border-radius: 999px;
  }}

  /* Footer */
  .footer {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 0 6px;
    font-size: 13px;
    font-weight: 500;
    color: #475569;
    letter-spacing: 0.04em;
  }}
</style>
</head>
<body>
  <div class="canvas">
    <div class="row row-top">
      <div class="card card-cyan hero">
        <div class="logo-wrap">
          <svg viewBox="0 0 120 120" width="118" height="118" xmlns="http://www.w3.org/2000/svg">
            <defs>
              <linearGradient id="orbGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stop-color="#22D3EE" />
                <stop offset="55%" stop-color="#60A5FA" />
                <stop offset="100%" stop-color="#A855F7" />
              </linearGradient>
              <filter id="logoGlow" x="-30%" y="-30%" width="160%" height="160%">
                <feGaussianBlur stdDeviation="4" result="b" />
                <feMerge>
                  <feMergeNode in="b" />
                  <feMergeNode in="SourceGraphic" />
                </feMerge>
              </filter>
            </defs>
            <circle cx="60" cy="60" r="34" fill="none" stroke="url(#orbGrad)" stroke-width="5.5" filter="url(#logoGlow)" />
            <ellipse cx="60" cy="60" rx="52" ry="18" transform="rotate(-34 60 60)"
                     fill="none" stroke="url(#orbGrad)" stroke-width="4.5" stroke-linecap="round" filter="url(#logoGlow)" />
            <circle cx="94" cy="36" r="4.5" fill="#67E8F9" />
          </svg>
        </div>
        <div class="hero-text">
          <div class="hero-title">Antigravity Wrapped {title_year}</div>
          <div class="hero-meta">
            <span><strong>{surface_badge}</strong> &nbsp;·&nbsp; {sessions:,} Sessions &nbsp;·&nbsp; {orbit_hrs} Active Orbit</span>
            {lang_pill_html}
          </div>
          <div class="badge-row">
            {badges_html}
          </div>
        </div>
      </div>

      <div class="card card-amber days-card">
        <div class="big-num">{active_days}</div>
        <div class="kicker">ACTIVE DAYS</div>
        <div class="streak-pill">{streak_label}</div>
      </div>
    </div>

    <div class="{mid_row_class}">
      <div class="card heatmap-card">
        <div class="card-header">
          <div class="card-label">{heatmap_title}</div>
          <div class="card-meta">{prompts:,} Prompts • {data["total_thinking"]:,} Thinking</div>
        </div>
        <div class="heatmap-wrap">
          {heatmap_svg}
        </div>
      </div>

{model_card_html}

      <div class="card card-violet clock-card">
        {clock_svg}
        <div class="clock-label">PEAK FLOW: {peak_label}</div>
        <div class="clock-sub">Longest Orbit: {fmt_duration(data["longest_session_secs"])}</div>
      </div>
    </div>

    <div class="row row-bot">
      <div class="card card-cyan stat-card">
        <div class="stat-val">{tok_val}</div>
        <div class="kicker">{tok_label}</div>
        <div class="stat-sub">{tok_sub}</div>
      </div>

      <div class="card card-cyan stat-card">
        <div class="stat-val">{tool_calls_fmt}</div>
        <div class="kicker">TOOL CALLS</div>
        <div class="stat-sub">{cmd_fmt} commands • {data["edit_calls"]:,} edits</div>
      </div>

      <div class="card card-violet stat-card">
        <div class="stat-val">{card2_val}</div>
        <div class="kicker">{card2_label}</div>
        <div class="stat-sub">{card2_sub}</div>
      </div>

      <div class="card card-amber skills-card">
        <div class="skills-header">
          <div class="skills-title">{sb_title}</div>
          <div class="skills-meta">{fmt_compact(sb_total)} {sb_unit}</div>
        </div>
        <div class="skills-list">
          {skill_board_html}
        </div>
      </div>
    </div>

    <div class="footer">
      <span>#AntigravityWrapped</span>
      <span>github.com/ryanrodemoyer/agy-wrapped</span>
    </div>
  </div>
</body>
</html>
'''


def find_chromium() -> str | None:
    candidates: list[str] = []
    for env_var in ("ANTIGRAVITY_WRAPPED_BROWSER", "CHROME_PATH"):
        val = os.environ.get(env_var)
        if val:
            candidates.append(val)

    sys_name = platform.system()
    if sys_name == "Darwin":
        candidates.extend([
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Arc.app/Contents/MacOS/Arc",
        ])
    elif sys_name == "Windows":
        for env in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            base = os.environ.get(env)
            if base:
                candidates.extend([
                    os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"),
                    os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"),
                    os.path.join(base, "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
                    os.path.join(base, "Chromium", "Application", "chrome.exe"),
                ])
    else:
        candidates.extend([
            "/usr/bin/google-chrome",
            "/usr/bin/google-chrome-stable",
            "/usr/bin/chromium",
            "/usr/bin/chromium-browser",
            "/snap/bin/chromium",
            "/usr/bin/brave-browser",
            "/usr/bin/microsoft-edge",
            "/usr/bin/microsoft-edge-stable",
        ])

    for bin_name in (
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "brave-browser",
        "microsoft-edge",
        "microsoft-edge-stable",
        "chrome",
        "msedge",
        "brave",
    ):
        found = shutil.which(bin_name)
        if found:
            candidates.append(found)

    for c in candidates:
        if os.path.isfile(c) and (sys_name == "Windows" or os.access(c, os.X_OK)):
            return c
    return None


def render_png(html_content: str, output_png: Path) -> bool:
    chrome = find_chromium()
    if not chrome:
        return False

    output_png.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tmp:
        tmp.write(html_content)
        tmp_path = Path(tmp.name)

    extra_kwargs: dict[str, Any] = {}
    if sys.platform == "win32":
        extra_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    try:
        for headless_flag in ("--headless=new", "--headless"):
            cmd = [
                chrome,
                headless_flag,
                "--disable-gpu",
                "--disable-extensions",
                "--hide-scrollbars",
                "--no-sandbox",
                "--force-device-scale-factor=2",
                "--window-size=1600,900",
                f"--screenshot={output_png.resolve()}",
                tmp_path.resolve().as_uri(),
            ]
            try:
                res = subprocess.run(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=35,
                    **extra_kwargs,
                )
            except Exception:
                continue
            if res.returncode == 0 and output_png.exists() and output_png.stat().st_size > 0:
                return True
        return False
    finally:
        try:
            tmp_path.unlink()
        except Exception:
            pass


def main() -> int:
    # Avoid UnicodeEncodeError on Windows cp1252 terminals
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    parser = argparse.ArgumentParser(description="Generate a local, deterministic Antigravity Wrapped PNG.")
    parser.add_argument(
        "--year",
        default=str(dt.date.today().year),
        help="Target year (e.g. 2026) or 'all' for all-time (default: current year).",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Output PNG path (default: ./antigravity-wrapped-<year>.png).",
    )
    parser.add_argument("--json", action="store_true", help="Print computed telemetry JSON to stdout.")
    parser.add_argument("--html-only", action="store_true", help="Write HTML file instead of rendering PNG.")
    args = parser.parse_args()

    target_year = None if str(args.year).lower() == "all" else int(args.year)
    data = collect_data(default_roots(), target_year)

    if args.json:
        print(json.dumps(data, indent=2))

    suffix = "all-time" if target_year is None else str(data["year"])
    out_path = Path(args.output) if args.output else Path.cwd() / f"antigravity-wrapped-{suffix}.png"
    html_content = render_html(data)

    if args.html_only:
        html_out = out_path.with_suffix(".html")
        html_out.parent.mkdir(parents=True, exist_ok=True)
        html_out.write_text(html_content, encoding="utf-8")
        print(f"HTML written to: {html_out.resolve()}")
        return 0

    ok = render_png(html_content, out_path)
    if ok:
        print(f"PNG written to: {out_path.resolve()}")
        return 0
    else:
        html_out = out_path.with_suffix(".html")
        html_out.parent.mkdir(parents=True, exist_ok=True)
        html_out.write_text(html_content, encoding="utf-8")
        print(
            f"No Chrome/Chromium binary found for headless PNG export. "
            f"Saved interactive HTML instead: {html_out.resolve()}",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
