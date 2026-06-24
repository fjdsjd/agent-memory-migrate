# Agent Memory Migrate

A CLI tool to migrate Claude Code agent memory, conversation history, and session transcripts between projects.

When you move a project from one directory to another, Claude Code's internal data at `~/.claude/projects/` still references the old path. This tool renames the project directory and replaces **all** path references inside JSONL transcript files (including sub-agents and history.jsonl) so that `claude -c` works seamlessly in the new location.

## Features

- **Three path formats replaced simultaneously**: JSON-escaped double-backslash (`D:\\path`), forward slash (`D:/path`), and Claude project directory name (`D--path`)
- **Sub-agent transcripts included**: Recursively scans all `subagents/agent-*.jsonl` files
- **history.jsonl updated**: Updates session history records
- **Auto-detection**: Extracts the actual project path from existing `cwd` fields in JSONL transcripts
- **Byte-level replacement**: Avoids all encoding and shell escaping issues
- **Dry-run mode**: Preview every change before executing
- **Backup support**: Creates timestamped backup before migration
- **Verification**: Scans for residual old-path references after migration
- **Zero dependencies**: Standard library only; works with Python 3.8+

## Installation

### Pre-built EXE (Windows)
Download `agent-memory-migrate.exe` from the [releases page](../../releases) and run it directly — no Python required.

### From source
```bash
git clone https://github.com/<your-username>/agent-memory-migrate.git
cd agent-memory-migrate
# No pip install needed — stdlib only
python migrate.py --help
```

### Build your own EXE
```bash
pip install pyinstaller
python build_exe.py
```

## Quick Start

```bash
# List all available projects
agent-memory-migrate --list

# Preview migration (always do this first)
agent-memory-migrate -s "D:\Old-Project" -t "E:\New-Project" --dry-run

# Execute with backup
agent-memory-migrate -s "D:\Old-Project" -t "E:\New-Project" --backup --force
```

## Usage

```
agent-memory-migrate [-h] -s SOURCE -t TARGET [--dry-run] [--backup] [--force] [-v]

Options:
  -s, --source        Source project path
  -t, --target        Target project path
  --source-name       Source Claude project name directly (e.g. D--Old-Project)
  --target-name       Target Claude project name directly (e.g. E--New-Project)
  --list              List all Claude projects and exit
  --dry-run           Preview changes without making them
  --backup            Backup source data before migration
  --force             Overwrite target if it already exists
  --no-verify         Skip final verification step
  -v, --verbose       Verbose output
```

### Examples

```bash
# By filesystem path
agent-memory-migrate -s "D:\GIS-Project\ChatShuangHu" -t "E:\Backup\ChatShuangHu" --dry-run

# By project name directly
agent-memory-migrate --source-name "D--GIS-Project-ChatShuangHu" --target-name "E--Backup-ChatShuangHu" --force

# Migrate current directory
agent-memory-migrate -s . -t "E:\New-Location" --backup --force
```

## What it does (in order)

1. **Backup** (optional): Copies source project to `~/.claude/backups/`
2. **Rename directory**: `projects/<old-name>` → `projects/<new-name>`
3. **Replace paths** in all JSONL files (main sessions + sub-agents)
4. **Update** `history.jsonl`
5. **Verify** no residual old-path references remain

## Three path formats replaced

| Format | Example | Location |
|--------|---------|----------|
| Double backslash (JSON-escaped) | `D:\\Projects\\foo` → `E:\\New\\bar` | `cwd` fields |
| Forward slash | `D:/Projects/foo` → `E:/New/bar` | User messages |
| Project directory name | `D--Projects-foo` → `E--New-bar` | Compaction summaries |

## After migration

Run `claude -c` in the target project directory to verify all sessions resume correctly.

## License

MIT
