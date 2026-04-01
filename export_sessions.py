#!/usr/bin/env python3
"""
OpenClaw Session Archiver
Converts raw OpenClaw JSONL session transcripts → human-readable Markdown archives.
Run manually or hook into your backup cron.
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


# === CONFIG — edit these to match your setup ===
STATE_DIR = Path("/home/dev/.openclaw")
SESSIONS_DIR = STATE_DIR / "agents" / "main" / "sessions"
SESSIONS_INDEX = SESSIONS_DIR / "sessions.json"
ARCHIVE_DIR = STATE_DIR / "session-archive"
# === END CONFIG ===


def parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def format_ts(value: str | None) -> str:
    dt = parse_ts(value)
    if not dt:
        return value or "unknown"
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def slugify(value: str, limit: int = 80) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")
    if not slug:
        return "session"
    return slug[:limit].rstrip("-") or "session"


def escape_md_link_label(value: str) -> str:
    return value.replace("[", "\\[").replace("]", "\\]")


def strip_sender_metadata(text: str) -> str:
    if text.startswith("Sender (untrusted metadata):"):
        parts = text.split("```\n\n", 1)
        if len(parts) == 2:
            return parts[1].strip()
    return text.strip()


def normalize_title(text: str) -> str:
    normalized = strip_sender_metadata(text)
    normalized = re.sub(r"^\[[^\]]+\]\s*", "", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return normalized[:120] or "session"


def first_text_from_content(content: list[dict[str, Any]] | None) -> str:
    if not content:
        return ""
    parts: list[str] = []
    for item in content:
        if item.get("type") == "text" and item.get("text"):
            parts.append(str(item["text"]))
    return "\n\n".join(parts).strip()


def extract_title(entries: list[dict[str, Any]], transcript_name: str) -> str:
    for entry in entries:
        if entry.get("type") != "message":
            continue
        message = entry.get("message") or {}
        if message.get("role") != "user":
            continue
        text = strip_sender_metadata(first_text_from_content(message.get("content")))
        if text:
            line = text.splitlines()[0].strip()
            return normalize_title(line)
    return transcript_name


def read_json(path: Path) -> Any:
    return json.loads(path.read_text())


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    with path.open() as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            entries.append(json.loads(line))
    return entries


def json_block(data: Any) -> str:
    return "```json\n" + json.dumps(data, indent=2, ensure_ascii=True) + "\n```"


def text_block(text: str) -> str:
    return "```text\n" + text.rstrip() + "\n```"


def render_content_item(item: dict[str, Any]) -> list[str]:
    item_type = item.get("type")
    if item_type == "text":
        return [item.get("text", "")]
    if item_type == "thinking":
        thinking = item.get("thinking", "")
        if not thinking:
            return []
        return ["**Thinking**", text_block(thinking)]
    if item_type == "toolCall":
        args = item.get("arguments", {})
        lines = [f"**Tool Call:** `{item.get('name', 'unknown')}`", json_block(args)]
        if item.get("thoughtSignature"):
            lines.append(f"Thought signature: `{item['thoughtSignature']}`")
        return lines
    return ["**Raw Content Item**", json_block(item)]


def render_message(entry: dict[str, Any]) -> list[str]:
    message = entry.get("message") or {}
    role = message.get("role", "unknown")
    lines = [f"## {role.title()}", f"- Timestamp: {format_ts(entry.get('timestamp') or message.get('timestamp'))}"]

    if role == "toolResult":
        lines.append(f"- Tool: `{message.get('toolName', 'unknown')}`")
        if message.get("toolCallId"):
            lines.append(f"- Tool call id: `{message['toolCallId']}`")
        if "isError" in message:
            lines.append(f"- isError: `{str(message.get('isError')).lower()}`")
        details = message.get("details")
        if details:
            lines.extend(["", "**Details**", json_block(details)])
    else:
        provider = message.get("provider")
        model = message.get("model")
        if provider or model:
            lines.append(f"- Model: `{provider or 'unknown'}/{model or 'unknown'}`")
        if message.get("stopReason"):
            lines.append(f"- Stop reason: `{message['stopReason']}`")
        if message.get("errorMessage"):
            lines.extend(["", "**Error**", text_block(message["errorMessage"])])

    content = message.get("content") or []
    for item in content:
        rendered = render_content_item(item)
        if rendered:
            lines.extend([""] + rendered)

    if not content and not message.get("errorMessage"):
        lines.extend(["", "_No content captured._"])

    usage = message.get("usage")
    if usage:
        lines.extend(["", "**Usage**", json_block(usage)])

    return lines


def render_non_message(entry: dict[str, Any]) -> list[str]:
    entry_type = entry.get("type", "unknown")
    lines = [f"## {entry_type.replace('_', ' ').title()}", f"- Timestamp: {format_ts(entry.get('timestamp'))}"]

    if entry_type == "session":
        lines.append(f"- Session id: `{entry.get('id', 'unknown')}`")
        if entry.get("cwd"):
            lines.append(f"- cwd: `{entry['cwd']}`")
        return lines

    if entry_type == "model_change":
        lines.append(f"- Provider: `{entry.get('provider', 'unknown')}`")
        lines.append(f"- Model id: `{entry.get('modelId', 'unknown')}`")
        return lines

    if entry_type == "thinking_level_change":
        lines.append(f"- Thinking level: `{entry.get('thinkingLevel', 'unknown')}`")
        return lines

    if entry_type == "custom":
        lines.append(f"- Custom type: `{entry.get('customType', 'unknown')}`")
        lines.extend(["", json_block(entry.get("data"))])
        return lines

    lines.extend(["", json_block(entry)])
    return lines


@dataclass
class TranscriptSummary:
    transcript_path: Path
    output_path: Path
    session_date: str
    title: str
    first_timestamp: str
    event_count: int


def active_session_map() -> dict[str, list[str]]:
    if not SESSIONS_INDEX.exists():
        return {}
    data = read_json(SESSIONS_INDEX)
    mapping: dict[str, list[str]] = {}
    for session_key, info in data.items():
        session_file = info.get("sessionFile")
        if not session_file:
            continue
        mapping.setdefault(session_file, []).append(session_key)
    return mapping


def transcript_paths() -> list[Path]:
    paths: list[Path] = []
    for path in sorted(SESSIONS_DIR.iterdir()):
        if not path.is_file():
            continue
        name = path.name
        if name == "sessions.json" or name.endswith(".lock"):
            continue
        if ".jsonl" not in name:
            continue
        paths.append(path)
    return paths


def render_transcript(path: Path, active_map: dict[str, list[str]]) -> TranscriptSummary | None:
    entries = read_jsonl(path)
    if not entries:
        return None

    session_entry = next((entry for entry in entries if entry.get("type") == "session"), entries[0])
    first_ts = session_entry.get("timestamp") or entries[0].get("timestamp")
    parsed = parse_ts(first_ts)
    session_date = parsed.astimezone(timezone.utc).strftime("%Y-%m-%d") if parsed else "unknown-date"
    title = extract_title(entries, path.name)
    title_slug = slugify(title)

    out_dir = ARCHIVE_DIR / session_date
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = path.name.replace(".", "_")
    output_path = out_dir / f"{stem}__{title_slug}.md"

    active_keys = active_map.get(str(path), [])
    heading = [
        f"# OpenClaw Session Archive: {title}",
        "",
        f"- Transcript file: `{path}`",
        f"- Session date: `{session_date}`",
        f"- First timestamp: `{format_ts(first_ts)}`",
        f"- Event count: `{len(entries)}`",
    ]
    if active_keys:
        heading.append(f"- Active session keys: {', '.join(f'`{key}`' for key in active_keys)}")
    heading.append("")
    heading.append("---")
    heading.append("")

    body: list[str] = []
    for entry in entries:
        if entry.get("type") == "message":
            body.extend(render_message(entry))
        else:
            body.extend(render_non_message(entry))
        body.extend(["", "---", ""])

    output_path.write_text("\n".join(heading + body).rstrip() + "\n")
    return TranscriptSummary(
        transcript_path=path,
        output_path=output_path,
        session_date=session_date,
        title=title,
        first_timestamp=format_ts(first_ts),
        event_count=len(entries),
    )


def write_indexes(summaries: list[TranscriptSummary]) -> None:
    by_date: dict[str, list[TranscriptSummary]] = {}
    for summary in summaries:
        by_date.setdefault(summary.session_date, []).append(summary)

    root_lines = [
        "# OpenClaw Session Archive",
        "",
        f"Generated at: `{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}`",
        "",
    ]
    for session_date in sorted(by_date.keys(), reverse=True):
        items = sorted(by_date[session_date], key=lambda item: item.first_timestamp)
        root_lines.append(f"## {session_date}")
        root_lines.append("")
        for item in items:
            rel_path = item.output_path.relative_to(ARCHIVE_DIR)
            root_lines.append(f"- [{escape_md_link_label(item.title)}]({rel_path.as_posix()})")
        root_lines.append("")
        day_index = ARCHIVE_DIR / session_date / "README.md"
        day_lines = [f"# {session_date}", ""]
        for item in items:
            day_lines.append(f"- [{escape_md_link_label(item.title)}]({item.output_path.name})")
            day_lines.append(f"  First timestamp: `{item.first_timestamp}`")
            day_lines.append(f"  Events: `{item.event_count}`")
            day_lines.append("")
        day_index.write_text("\n".join(day_lines).rstrip() + "\n")

    (ARCHIVE_DIR / "README.md").write_text("\n".join(root_lines).rstrip() + "\n")


def cleanup_stale_markdown(summaries: list[TranscriptSummary]) -> None:
    keep = {summary.output_path.resolve() for summary in summaries}
    keep.add((ARCHIVE_DIR / "README.md").resolve())
    for path in ARCHIVE_DIR.glob("**/*.md"):
        if path.resolve() in keep:
            continue
        if path.name == "README.md":
            continue
        path.unlink(missing_ok=True)


def main() -> int:
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    active_map = active_session_map()
    summaries: list[TranscriptSummary] = []
    for transcript_path in transcript_paths():
        summary = render_transcript(transcript_path)
        if summary:
            summaries.append(summary)
    write_indexes(summaries)
    cleanup_stale_markdown(summaries)
    print(f"Exported {len(summaries)} transcripts to {ARCHIVE_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
