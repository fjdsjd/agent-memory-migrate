#!/usr/bin/env python3
"""
Agent Memory Migration Tool
============================
Migrate Claude Code agent memory, conversation history, and all path references
from one project path to another. After migration, `claude -c` in the target
project resumes all existing sessions seamlessly.

Key behaviors (pitfall-driven):
  1. Renames project directory FIRST, then replaces file content
  2. Replaces ALL 3 path formats simultaneously:
     - Double-backslash (JSON-escaped, in cwd fields)
     - Forward slash     (user messages)
     - Project dir name  (compaction summary refs)
  3. Includes sub-agent JSONL files (easy to miss)
  4. Updates history.jsonl (easy to miss)
  5. Auto-detects the actual source path from existing JSONL data
  6. Uses byte-level replacement to avoid all shell/text escaping issues
"""

import argparse
import datetime
import json
import os
import re
import shutil
import sys
from pathlib import Path


# ---------------------------------------------------------------------------
# Path conversion
# ---------------------------------------------------------------------------

def path_to_project_name(path: str) -> str:
    """Convert a filesystem path to Claude's project directory name.

    D:\\GIS-Project\\ChatShuangHu  -->  D--GIS-Project-ChatShuangHu
    /home/user/projects/foo        -->  home-user-projects-foo
    """
    abs_path = os.path.abspath(path)
    return abs_path.replace(":\\", "--").replace("\\", "-").replace("/", "-")


def project_name_to_path(name: str) -> str:
    """Reverse Claude project name back to a filesystem path (best effort).

    D--GIS-Project-ChatShuangHu-demos-ShuangHuAI
    → D:\\GIS-Project\\ChatShuangHu\\demos\\ShuangHuAI
    """
    if len(name) >= 3 and name[1:3] == "--":
        drive = name[0] + ":"
        rest = name[3:]
        return drive + "\\" + rest.replace("-", "\\")
    else:
        return "/" + name.replace("-", "/")


def get_claude_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR", os.path.join(Path.home(), ".claude")))


def get_projects_dir() -> Path:
    return get_claude_dir() / "projects"


# ---------------------------------------------------------------------------
# Source path auto-detection
# ---------------------------------------------------------------------------

def detect_source_path_from_files(project_dir: Path) -> str | None:
    """Scan a project's JSONL files to find the actual filesystem path recorded.

    Reads the 'cwd' field from session JSONL records. Claude records the
    working directory in each conversation turn, which is the canonical
    source of truth for the project path.

    Returns the most common cwd value, or None if not found.
    """
    cwd_counts: dict[str, int] = {}

    for f in sorted(project_dir.glob("*.jsonl")):
        try:
            # Only scan root-level session files (not subagents)
            # Read first ~2MB to find cwd entries
            file_size = f.stat().st_size
            read_size = min(file_size, 2 * 1024 * 1024)
            with open(f, "rb") as fh:
                data = fh.read(read_size)
            text = data.decode("utf-8", errors="replace")

            # Extract "cwd": "<value>" from JSON
            for m in re.finditer(r'"cwd"\s*:\s*"((?:[^"\\]|\\.)*)"', text):
                try:
                    cwd = json.loads(f'"{m.group(1)}"')
                    cwd = os.path.normpath(cwd)
                    cwd_counts[cwd] = cwd_counts.get(cwd, 0) + 1
                except (json.JSONDecodeError, ValueError):
                    continue
        except (OSError, PermissionError):
            continue

    if not cwd_counts:
        return None

    # Return the most common cwd
    return max(cwd_counts, key=cwd_counts.get)


def resolve_source(source_input: str, is_name: bool = False) -> tuple[Path, str, str]:
    """Resolve source project.

    Returns: (project_dir, detected_source_path, project_name)
    """
    projects_dir = get_projects_dir()

    if is_name:
        # User provided exact project name
        proj_name = source_input
        proj_dir = projects_dir / proj_name
        if not proj_dir.exists():
            # Case-insensitive fallback (Windows)
            if os.name == "nt":
                for d in projects_dir.iterdir():
                    if d.is_dir() and d.name.lower() == proj_name.lower():
                        proj_dir = d
                        proj_name = d.name
                        break
            if not proj_dir.exists():
                raise SystemExit(
                    f"Source project not found: {proj_dir}\n"
                    f"Use --list to see all available projects."
                )
    else:
        # User provided filesystem path
        proj_name = path_to_project_name(source_input)
        proj_dir = projects_dir / proj_name

        if not proj_dir.exists():
            # Fuzzy search: the path might differ in character case or
            # Claude might have normalized some characters (e.g. _ → -)
            found = _fuzzy_find_project(source_input, projects_dir)
            if found:
                proj_dir = found
                proj_name = found.name
                print(f"[info] Source project found via fuzzy match: {proj_name}")
            else:
                raise SystemExit(
                    f"Source project directory not found:\n"
                    f"  Computed name: {proj_name}\n"
                    f"  Looked in:     {projects_dir}\n\n"
                    f"The source project may not have been opened with Claude Code.\n"
                    f"Use --list to see all available projects, or --source-name to\n"
                    f"specify the exact project name directly."
                )

    # Auto-detect the actual source path from the JSONL files
    detected = detect_source_path_from_files(proj_dir)
    if detected:
        source_path = detected
        if not is_name:
            user_path = os.path.abspath(source_input)
            if os.path.normpath(user_path) != os.path.normpath(detected):
                print(f"[info] Auto-detected source path: {detected}")
                print(f"       (differs from input: {user_path})")
    else:
        # Fall back to the project-name-to-path conversion
        source_path = project_name_to_path(proj_name)

    return proj_dir, source_path, proj_name


def _fuzzy_find_project(input_path: str, projects_dir: Path) -> Path | None:
    """Try to find a project dir when the exact name doesn't match.

    Claude may normalize path characters (e.g. spaces, unicode) when creating
    project directory names. This function tries alternative normalizations.
    """
    abs_path = os.path.abspath(input_path)

    # Try normalizing the path with os.path.normpath first
    norm = os.path.normpath(abs_path)
    proj_name = path_to_project_name(norm)
    candidate = projects_dir / proj_name
    if candidate.exists():
        return candidate

    # Try resolving symlinks / real path
    try:
        real = os.path.realpath(abs_path)
        if real != abs_path:
            proj_name = path_to_project_name(real)
            candidate = projects_dir / proj_name
            if candidate.exists():
                return candidate
    except (OSError, ValueError):
        pass

    # Try matching the tail portion (project folder name) against all projects
    tail = os.path.basename(abs_path.rstrip("\\/"))
    matches = []
    for d in projects_dir.iterdir():
        if not d.is_dir():
            continue
        if d.name.endswith("-" + tail) or d.name.endswith("-" + tail.lower()):
            matches.append(d)

    if len(matches) == 1:
        return matches[0]

    return None


# ---------------------------------------------------------------------------
# Byte-level path replacement
# ---------------------------------------------------------------------------

def _build_replacements(old_path: str, new_path: str,
                        old_proj_name: str, new_proj_name: str) -> list[tuple[bytes, bytes]]:
    """Build (old_bytes, new_bytes) pairs for all 3 path formats."""
    pairs = []

    # Format 1: Double backslash (JSON-escaped) — D:\\Projects\\foo
    old_json = old_path.replace("\\", "\\\\")
    new_json = new_path.replace("\\", "\\\\")
    if old_json != new_json:
        pairs.append((old_json.encode("utf-8"), new_json.encode("utf-8")))

    # Format 2: Forward slash — D:/Projects/foo
    old_fwd = old_path.replace("\\", "/")
    new_fwd = new_path.replace("\\", "/")
    if old_fwd != new_fwd:
        pairs.append((old_fwd.encode("utf-8"), new_fwd.encode("utf-8")))

    # Format 3: Claude project directory name — D--Projects-foo
    if old_proj_name != new_proj_name:
        pairs.append((old_proj_name.encode("utf-8"), new_proj_name.encode("utf-8")))

    return pairs


def replace_in_file(filepath: Path, replacements: list[tuple[bytes, bytes]]) -> int:
    """Replace all byte patterns in a file. Returns number of replacements made.

    Uses temp-file + rename for atomic safety on large files.
    """
    try:
        with open(filepath, "rb") as f:
            data = f.read()
    except (OSError, PermissionError) as e:
        print(f"    Warning: Cannot read {filepath}: {e}")
        return 0

    original = data
    count = 0
    for old_bytes, new_bytes in replacements:
        n = data.count(old_bytes)
        if n > 0:
            data = data.replace(old_bytes, new_bytes)
            count += n

    if data != original:
        tmp = filepath.with_suffix(filepath.suffix + ".tmp")
        try:
            with open(tmp, "wb") as f:
                f.write(data)
            tmp.replace(filepath)
        finally:
            if tmp.exists():
                tmp.unlink()
        return count

    return 0


# ---------------------------------------------------------------------------
# File scanning
# ---------------------------------------------------------------------------

def collect_jsonl_files(project_dir: Path) -> list[Path]:
    """Collect all .jsonl files (main sessions + subagents)."""
    if not project_dir.exists():
        return []
    files = []
    for f in project_dir.rglob("*.jsonl"):
        if f.is_file():
            files.append(f)
    files.sort(key=lambda p: (len(p.relative_to(project_dir).parts), str(p)))
    return files


def count_items(path: Path) -> tuple[int, int]:
    """Count files and total size recursively."""
    if not path.exists():
        return 0, 0
    if path.is_file():
        try:
            return 1, path.stat().st_size
        except OSError:
            return 1, 0
    fc, sz = 0, 0
    for f in path.rglob("*"):
        if f.is_file():
            fc += 1
            try:
                sz += f.stat().st_size
            except OSError:
                pass
    return fc, sz


def format_size(size_bytes: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size_bytes < 1024:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024
    return f"{size_bytes:.1f} TB"


# ---------------------------------------------------------------------------
# Core migration
# ---------------------------------------------------------------------------

class MigrationError(Exception):
    pass


def run_migration(source_dir: Path, target_dir: Path,
                  source_path: str, target_path: str,
                  old_proj_name: str, new_proj_name: str,
                  dry_run: bool = False, force: bool = False,
                  backup: bool = False, no_verify: bool = False,
                  verbose: bool = False) -> dict:
    """Execute the full migration pipeline.

    Steps:
      1. Backup (optional)
      2. Handle existing target (--force)
      3. Rename project directory
      4. Replace paths in all JSONL files
      5. Replace paths in history.jsonl
      6. Verify
    """
    stats = {
        "dir_renamed": False,
        "jsonl_files_processed": 0,
        "jsonl_files_modified": 0,
        "total_replacements": 0,
        "history_modified": False,
        "history_replacements": 0,
        "backup_path": None,
    }

    replacements = _build_replacements(source_path, target_path, old_proj_name, new_proj_name)

    # --- Dry-run ---
    if dry_run:
        _dry_run_report(source_path, target_path, old_proj_name, new_proj_name,
                        source_dir, target_dir, replacements)
        return {"status": "dry_run"}

    print(f"Migrating agent data...")
    print(f"  Source path : {source_path}")
    print(f"  Target path : {target_path}")
    print(f"  Source dir  : {source_dir}")
    print(f"  Target dir  : {target_dir}")
    print()

    # --- Step 0: Backup ---
    if backup:
        backup_root = get_claude_dir() / "backups"
        backup_root.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_dir = backup_root / f"projects_{old_proj_name}_{timestamp}"
        shutil.copytree(source_dir, backup_dir)
        stats["backup_path"] = str(backup_dir)
        print(f"[backup] {backup_dir}")

    # --- Step 1: Handle target ---
    if target_dir.exists():
        if force:
            print(f"[move] Removing existing target (--force)")
            shutil.rmtree(target_dir)
        else:
            raise MigrationError(
                f"Target project directory already exists:\n"
                f"  {target_dir}\n\n"
                f"Use --force to overwrite it."
            )

    # --- Step 2: Rename project directory ---
    # PITFALL #1: MUST rename dir BEFORE replacing file content
    print(f"[move] {source_dir.name} → {target_dir.name}")
    source_dir.rename(target_dir)
    stats["dir_renamed"] = True

    # --- Step 3: Replace paths in ALL JSONL files ---
    # PITFALL #4: includes subagent files
    jsonl_files = collect_jsonl_files(target_dir)
    print(f"\n[replace] Processing {len(jsonl_files)} .jsonl file(s)...")

    for f in jsonl_files:
        rel = f.relative_to(target_dir)
        n = replace_in_file(f, replacements)
        stats["jsonl_files_processed"] += 1
        if n > 0:
            stats["jsonl_files_modified"] += 1
            stats["total_replacements"] += n
            print(f"  {n:>6d} in {rel}")
        elif verbose:
            print(f"  {n:>6d} in {rel}")

    # --- Step 4: Update history.jsonl ---
    # PITFALL #5: history.jsonl also records project paths
    history_file = get_claude_dir() / "history.jsonl"
    if history_file.exists():
        n = replace_in_file(history_file, replacements)
        stats["history_replacements"] = n
        if n > 0:
            stats["history_modified"] = True
            print(f"\n[history] {n} replacement(s) in history.jsonl")
        elif verbose:
            print(f"\n[history] No matching paths in history.jsonl")
    elif verbose:
        print(f"\n[history] history.jsonl not found, skipping")

    # --- Step 5: Verify ---
    if not no_verify:
        _verify(target_dir, history_file, source_path, old_proj_name)

    return stats


def _dry_run_report(source_path, target_path, old_proj_name, new_proj_name,
                    source_dir, target_dir, replacements):
    """Print detailed dry-run report."""
    print(f"[DRY RUN] Preview")
    print(f"  {source_path}")
    print(f"  → {target_path}")
    print()

    print(f"Step 1 — Rename project directory:")
    print(f"  {source_dir}")
    print(f"  → {target_dir}")
    if target_dir.exists():
        print(f"  ⚠  Target exists (needs --force)")
    print()

    jsonl_files = collect_jsonl_files(source_dir)
    print(f"Step 2 — Replace paths in {len(jsonl_files)} .jsonl file(s):")
    total = 0
    files_with_hits = 0
    for f in jsonl_files:
        try:
            data = f.read_bytes()
        except (OSError, PermissionError):
            continue
        fc = 0
        for old_bytes, _ in replacements:
            fc += data.count(old_bytes)
        if fc > 0:
            rel = f.relative_to(source_dir)
            print(f"  ~{fc:>6d} in {rel}")
            total += fc
            files_with_hits += 1
    if files_with_hits == 0:
        print(f"  (no matches found — check source path)")
    else:
        print(f"  Total: ~{total} replacement(s) in {files_with_hits} file(s)")
    print()

    history_file = get_claude_dir() / "history.jsonl"
    print(f"Step 3 — Update history.jsonl:")
    if history_file.exists():
        try:
            data = history_file.read_bytes()
        except (OSError, PermissionError):
            data = b""
        hc = sum(data.count(old) for old, _ in replacements)
        if hc > 0:
            print(f"  ~{hc} replacement(s)")
        else:
            print(f"  No matching paths")
    else:
        print(f"  history.jsonl not found")
    print()

    print("Replacement patterns:")
    for old_bytes, new_bytes in replacements:
        print(f"  {old_bytes.decode('utf-8')}")
        print(f"  → {new_bytes.decode('utf-8')}")
        print()

    print("Run without --dry-run to execute.")


def _verify(project_dir: Path, history_file: Path, old_path: str, old_proj_name: str):
    """Check for residual old-path references."""
    old_patterns = [
        (old_proj_name.encode("utf-8"), "proj-name"),
        (old_path.replace("\\", "\\\\").encode("utf-8"), "json-path"),
        (old_path.replace("\\", "/").encode("utf-8"), "fwd-path"),
    ]

    remaining = []
    for f in collect_jsonl_files(project_dir):
        try:
            data = f.read_bytes()
        except (OSError, PermissionError):
            continue
        for pat, pat_type in old_patterns:
            c = data.count(pat)
            if c > 0:
                remaining.append((str(f.relative_to(project_dir)), pat_type, c))

    if history_file and history_file.exists():
        try:
            data = history_file.read_bytes()
        except (OSError, PermissionError):
            data = b""
        for pat, pat_type in old_patterns:
            c = data.count(pat)
            if c > 0:
                remaining.append(("history.jsonl", pat_type, c))

    if remaining:
        print(f"\n[verify] ⚠  WARNING — residual old-path references found:")
        for filepath, pat_type, count in remaining:
            print(f"  {count}x [{pat_type}] in {filepath}")
        print(f"  These may be cross-project references from other projects.")
    else:
        print(f"\n[verify] OK — no residual old-path references")


# ---------------------------------------------------------------------------
# --list
# ---------------------------------------------------------------------------

def list_projects():
    projects_dir = get_projects_dir()
    if not projects_dir.exists():
        print("No Claude projects found.")
        return

    rows = []
    for d in sorted(projects_dir.iterdir()):
        if not d.is_dir():
            continue
        has_memory = (d / "memory").exists()
        mf, ms = count_items(d / "memory") if has_memory else (0, 0)
        cf, cs = 0, 0
        for item in d.iterdir():
            if item.name == "memory":
                continue
            fc, sz = count_items(item)
            cf += fc
            cs += sz
        jc = len(collect_jsonl_files(d))
        rows.append((d.name, has_memory, mf, ms, cf, cs, jc))

    if not rows:
        print("No Claude projects found.")
        return

    print(f"{'Project Name':<62} {'Memory':>12} {'JSONL':>6} {'Total':>14}")
    print("-" * 98)
    for name, has_mem, mf, ms, cf, cs, jc in rows:
        mem_str = f"{mf}f/{format_size(ms)}" if has_mem else "(none)"
        total_str = f"{cf}f/{format_size(cs)}" if cf > 0 else "(none)"
        print(f"{name:<62} {mem_str:>12} {jc:>5}f {total_str:>14}")
    print(f"\nTotal: {len(rows)} project(s)")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        prog="agent-memory-migrate",
        description="Migrate Claude Code agent memory + conversations between projects.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --list
  %(prog)s -s "D:\\Old-Project" -t "E:\\New-Project" --dry-run
  %(prog)s -s "D:\\Old-Project" -t "E:\\New-Project" --backup --force
  %(prog)s --source-name "D--Old-Project-foo" --target-name "E--New-Project-bar"
  %(prog)s -s . -t "E:\\New-Location" -v
        """,
    )

    parser.add_argument("-s", "--source", default=None,
                        help="Source project filesystem path (pathA).")
    parser.add_argument("-t", "--target", default=None,
                        help="Target project filesystem path (pathB).")
    parser.add_argument("--source-name", default=None,
                        help="Source Claude project name (e.g. 'D--Old-Project').")
    parser.add_argument("--target-name", default=None,
                        help="Target Claude project name (e.g. 'E--New-Project').")
    parser.add_argument("--list", action="store_true",
                        help="List all Claude projects and exit.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Preview changes without making them.")
    parser.add_argument("--backup", action="store_true",
                        help="Backup source project data before migration.")
    parser.add_argument("--force", action="store_true",
                        help="Overwrite target if it already exists.")
    parser.add_argument("--no-verify", action="store_true",
                        help="Skip final verification step.")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="Verbose output.")

    args = parser.parse_args()

    if args.list:
        list_projects()
        return

    # --- Resolve source ---
    if args.source_name:
        source_dir, source_path, old_proj_name = resolve_source(args.source_name, is_name=True)
    elif args.source:
        source_dir, source_path, old_proj_name = resolve_source(args.source, is_name=False)
    else:
        parser.error("Either --source/-s or --source-name is required.")

    # --- Resolve target ---
    if args.target_name:
        target_path = project_name_to_path(args.target_name)
        new_proj_name = args.target_name
    elif args.target:
        target_path = os.path.abspath(args.target)
        new_proj_name = path_to_project_name(args.target)
    else:
        parser.error("Either --target/-t or --target-name is required.")

    target_dir = get_projects_dir() / new_proj_name

    if old_proj_name == new_proj_name:
        print("Error: Source and target resolve to the same project. Nothing to do.")
        sys.exit(1)

    # --- Run ---
    try:
        stats = run_migration(
            source_dir=source_dir,
            target_dir=target_dir,
            source_path=source_path,
            target_path=target_path,
            old_proj_name=old_proj_name,
            new_proj_name=new_proj_name,
            dry_run=args.dry_run,
            force=args.force,
            backup=args.backup,
            no_verify=args.no_verify,
            verbose=args.verbose,
        )
    except MigrationError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    if not args.dry_run:
        print(f"\n{'─' * 50}")
        print("Summary:")
        print(f"  Directory:     {'renamed' if stats['dir_renamed'] else 'unchanged'}")
        print(f"  JSONL files:   {stats['jsonl_files_modified']} modified "
              f"({stats['total_replacements']} replacements) "
              f"/ {stats['jsonl_files_processed']} scanned")
        if stats["history_modified"]:
            print(f"  history.jsonl: {stats['history_replacements']} replacements")
        if stats["backup_path"]:
            print(f"  Backup:        {stats['backup_path']}")
        print(f"\nRun `claude -c` in the target project to continue sessions.")


if __name__ == "__main__":
    main()
