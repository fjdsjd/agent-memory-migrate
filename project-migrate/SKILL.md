---
name: project-migrate
description: Migrate Claude Code project data (agent memory, conversation history, session transcripts) from one path to another. Use this skill whenever the user wants to move, migrate, transfer, copy, or relocate their Claude Code agent data between projects or directories. Also use when the user mentions project migration, moving agent memory, transferring sessions, relocating a project and wanting to keep Claude Code history, or anything about preserving Claude Code conversations when changing project paths. This skill handles all path format conversions inside JSONL files (including sub-agent transcripts and history.jsonl) that are required for `claude -c` to work in the new location.
---

# Project Migration

## Overview

When a user moves a project from one directory to another (e.g., `D:\old-project` → `E:\new-project`), Claude Code's internal data at `~/.claude/projects/` still references the old path. Simply renaming the project directory is not enough — the JSONL transcript files contain path references in **three different formats** that all need to be updated for sessions to resume correctly.

This skill bundles two forms of the migration tool:

- **Python script**: `scripts/migrate.py` — zero dependencies (stdlib only), works anywhere Python 3.8+ is installed
- **Pre-built EXE**: `scripts/agent-memory-migrate.exe` — standalone, no Python required (Windows)

Prefer the EXE when Python may not be available; prefer the script otherwise (easier to inspect, cross-platform).

## Quick Decision Flow

```
User says "migrate project from A to B"
  │
  ├─ Step 1: Confirm source (A) and target (B) paths with the user
  │
  ├─ Step 2: Run --dry-run to preview what will happen
  │     scripts/agent-memory-migrate.exe -s "A" -t "B" --dry-run
  │     (or: python scripts/migrate.py -s "A" -t "B" --dry-run)
  │
  ├─ Step 3: If dry-run looks correct, execute with --backup --force
  │     scripts/agent-memory-migrate.exe -s "A" -t "B" --backup --force
  │
  └─ Step 4: Tell the user to run `claude -c` in the new location to verify
```

## Usage

Pick either the EXE or the Python script — all flags are identical.

**EXE (Windows, no Python needed)**:
```bash
scripts/agent-memory-migrate.exe --list
scripts/agent-memory-migrate.exe -s "D:\Old" -t "E:\New" --dry-run
scripts/agent-memory-migrate.exe -s "D:\Old" -t "E:\New" --backup --force
```

**Python script (cross-platform, requires Python 3.8+)**:
```bash
python scripts/migrate.py --list
python scripts/migrate.py -s "D:\Old" -t "E:\New" --dry-run
python scripts/migrate.py -s "D:\Old" -t "E:\New" --backup --force
```

### 1. List available projects

Shows all projects in `~/.claude/projects/` with their data sizes.

### 2. Dry-run (always do this first)

The dry-run shows exactly:
- Which project directory will be renamed
- How many replacements in each JSONL file (main sessions + sub-agents)
- How many replacements in history.jsonl
- The 3 path format patterns being replaced

**If the source project is not found**, help the user identify the correct name by running `--list` first, or use `--source-name` to specify the exact project directory name directly.

### 3. Execute migration

Flags:
- `--backup`: Creates a backup in `~/.claude/backups/` before making changes
- `--force`: Overwrites the target if it already exists
- `-v` / `--verbose`: Shows files that had zero replacements too

### 4. Using project names directly

If the path-to-name conversion doesn't match (e.g., due to character normalization), use:

```bash
scripts/agent-memory-migrate.exe --source-name "D--Old-Project-foo" --target-name "E--New-Project-bar" --dry-run
```

Get the exact names from `--list`.

## What the Script Does

The migration runs in this exact order (order matters):

1. **Backup** (if `--backup`): Copies the source project directory to `~/.claude/backups/`
2. **Rename project directory**: `projects/<old-name>` → `projects/<new-name>` — must happen BEFORE content replacement
3. **Replace paths in ALL JSONL files**: Including `subagents/agent-*.jsonl` files (easy to miss)
4. **Update history.jsonl**: `~/.claude/history.jsonl` also contains project path references
5. **Verify**: Scans for any residual old-path references

## Three Path Formats Replaced

The script performs **byte-level** replacement of all three formats simultaneously:

| Format | Example (old → new) | Where it appears |
|--------|---------------------|------------------|
| Double backslash (JSON-escaped) | `D:\\Projects\\foo` → `E:\\New\\bar` | `cwd` fields in JSONL |
| Forward slash | `D:/Projects/foo` → `E:/New/bar` | User messages |
| Project directory name | `D--Projects-foo` → `E--New-bar` | Compaction summaries |

## Common Pitfalls

- **Path mismatch**: The user might provide a path that doesn't exactly match what's recorded in the JSONL files (e.g., different case, trailing slash). The script auto-detects the actual path from the `cwd` field in existing transcripts. If there's a mismatch, it prints a warning and uses the detected path.
- **Source not found**: If `--source` doesn't resolve to an existing project directory, use `--list` to find the correct name, then use `--source-name`.
- **Target already exists**: Use `--force` to overwrite, otherwise the script errors out.

## After Migration

Tell the user:
1. The migration is complete — summary shows files modified and replacements made
2. They can run `claude -c` in the target project directory to resume sessions
3. The backup is at `~/.claude/backups/` in case they need to restore
