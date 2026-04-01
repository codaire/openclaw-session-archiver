# OpenClaw Session Archiver

**Convert raw OpenClaw session transcripts → human-readable Markdown archives.**

Run this script before each backup to preserve your agent conversations in a readable, searchable format. Outputs dated Markdown files organized by session date, with a root index linking to everything.

---

## What It Does

- Reads raw JSONL transcripts from your OpenClaw session directory
- Renders each entry as clean Markdown:
  - **Messages** — role, model, timestamp, content (text, tool calls, thinking blocks)
  - **Tool results** — tool name, arguments, output, errors
  - **Model changes** — provider/model switching events
  - **Usage stats** — token usage per message
- Auto-generates a title from your first message
- Creates a dated archive folder + root index
- Cleans up stale Markdown files for old sessions
- Skips currently-active sessions (detected via `sessions.json`)

---

## Requirements

- Python 3.10+
- OpenClaw (any recent version)

---

## Quick Start

```bash
# 1. Edit the config section at the top of the script:
#    STATE_DIR   → path to your OpenClaw state directory
#    ARCHIVE_DIR → where you want the Markdown archives written

# 2. Run:
python3 export_sessions.py

# 3. Output lands in ~/.openclaw/session-archive/:
#    session-archive/
#    ├── README.md              ← root index (all sessions)
#    ├── 2026-03-31/
#    │   ├── README.md          ← day index
#    │   └── sessions.json__...md
#    └── 2026-03-30/
```

---

## Cron Setup (run before your daily backup)

```bash
# /etc/cron.d/openclaw-archive
0 2 * * * dev python3 /path/to/export_sessions.py >> /var/log/openclaw-archive.log 2>&1
```

Or integrate it directly into your backup script:

```bash
python3 /path/to/export_sessions.py
# ... then restic backup session-archive/ ...
```

---

## Output Format

Each archived session includes:

- **Heading** — auto-generated title from your first message
- **Metadata** — transcript path, session date, timestamp, event count
- **Body** — all messages, tool calls, model changes, thinking blocks, usage stats

```markdown
# OpenClaw Session Archive: Deploy the site to Hostinger

- Transcript file: `/home/dev/.openclaw/agents/main/sessions/sessions.jsonl`
- Session date: `2026-03-31`
- First timestamp: `2026-03-31 17:30:00 UTC`
- Event count: `47`

---

## User
- Timestamp: 2026-03-31 17:30:00 UTC
- Model: `kilocode/minimax/minimax-m2.7`

**Tool Call:** `exec`
```json
{
  "command": "bash deploy.sh"
}
```

---

## Assistant
- Timestamp: 2026-03-31 17:30:05 UTC

Starting deployment...
```

---

## Config Reference

| Variable | Default | Description |
|----------|---------|-------------|
| `STATE_DIR` | `~/.openclaw` | OpenClaw state directory |
| `SESSIONS_DIR` | `$STATE_DIR/agents/main/sessions` | Where session JSONL files live |
| `SESSIONS_INDEX` | `$SESSIONS_DIR/sessions.json` | Active session manifest |
| `ARCHIVE_DIR` | `$STATE_DIR/session-archive` | Output directory for Markdown files |

---

## Why This?

OpenClaw stores raw JSONL transcripts — great for replay, bad for reading. This script gives you:

- 📖 Human-readable conversation archives
- 🔍 Grep-friendly Markdown (search across all sessions with one command)
- 📅 Dated organization (find sessions by day)
- 🔗 Auto-generated index linking everything
- 🪦 Active session awareness (never archives a live session)

---

## License

MIT — free to use, modify, distribute.
