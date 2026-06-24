#!/usr/bin/env python3
"""Build agent-memory-migrate into a standalone .exe using PyInstaller.

Usage:
    python build_exe.py
"""

import subprocess
import sys
from pathlib import Path


def main():
    project_dir = Path(__file__).resolve().parent
    script = project_dir / "migrate.py"

    # Ensure pyinstaller is available
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("PyInstaller not found. Installing...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller"])

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",
        "--console",
        "--name", "agent-memory-migrate",
        "--distpath", str(project_dir / "dist"),
        "--workpath", str(project_dir / "build"),
        "--specpath", str(project_dir),
        "--clean",
        str(script),
    ]

    print(f"Building: {' '.join(cmd)}")
    result = subprocess.run(cmd, cwd=str(project_dir))
    if result.returncode == 0:
        exe = project_dir / "dist" / "agent-memory-migrate.exe"
        size_mb = exe.stat().st_size / (1024 * 1024)
        print(f"\nBuild successful: {exe} ({size_mb:.1f} MB)")
    else:
        print("\nBuild failed!")
        sys.exit(result.returncode)


if __name__ == "__main__":
    main()
