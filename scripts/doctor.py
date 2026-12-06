#!/usr/bin/env python3
"""Check local development tools without installing software or fetching data."""
from __future__ import annotations

import shutil
import subprocess
import sys


REQUIRED = {
    "Rust compiler": ("rustc", ["--version"]),
    "Cargo": ("cargo", ["--version"]),
    "uv": ("uv", ["--version"]),
    "Go": ("go", ["version"]),
    "Node.js": ("node", ["--version"]),
    "pnpm": ("pnpm", ["--version"]),
}
OPTIONAL = {
    "Docker Compose": ("docker", ["compose", "version"]),
    "PostgreSQL client": ("psql", ["--version"]),
}


def main() -> int:
    missing = []
    print(f"OK       Python: {sys.version.split()[0]}")
    if sys.version_info < (3, 11):
        print("MISSING  Python 3.11 or later is required.")
        missing.append("Python 3.11 or later")
    for label, (command, args) in REQUIRED.items():
        executable = shutil.which(command)
        if not executable:
            print(f"MISSING  {label} ({command})")
            missing.append(label)
            continue
        result = subprocess.run(
            [executable, *args], capture_output=True, text=True, check=False
        )
        if result.returncode:
            print(f"ERROR    {label}: {result.stderr.strip() or 'version check failed'}")
            missing.append(label)
            continue
        version = (result.stdout or result.stderr).strip().splitlines()
        print(f"OK       {label}: {version[0] if version else 'available'}")

    for label, (command, args) in OPTIONAL.items():
        executable = shutil.which(command)
        if not executable:
            print(f"OPTIONAL {label} is unavailable; PostgreSQL persistence needs Docker Compose.")
            continue
        result = subprocess.run(
            [executable, *args], capture_output=True, text=True, check=False
        )
        if result.returncode:
            print(f"OPTIONAL {label} check failed.")
            continue
        version = (result.stdout or result.stderr).strip().splitlines()
        print(f"OPTIONAL {label}: {version[0] if version else 'available'}")

    print("No datasets were downloaded or changed by this check.")
    if missing:
        print("Install the missing required tools, then run 'make doctor' again.")
        return 1
    print("Required local development tools are available.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
