#!/usr/bin/env python3
"""Bump project version. Usage: python scripts/bump_version.py [patch|minor|major]"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION_FILE = ROOT / "VERSION"


def read_version() -> tuple[int, int, int]:
    text = VERSION_FILE.read_text(encoding="utf-8").strip()
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)$", text)
    if not m:
        raise SystemExit(f"invalid VERSION: {text!r}")
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def bump(kind: str) -> str:
    major, minor, patch = read_version()
    if kind == "major":
        major, minor, patch = major + 1, 0, 0
    elif kind == "minor":
        minor, patch = minor + 1, 0
    elif kind == "patch":
        patch += 1
    else:
        raise SystemExit("usage: bump_version.py [patch|minor|major]")
    ver = f"{major}.{minor}.{patch}"
    VERSION_FILE.write_text(ver + "\n", encoding="utf-8")
    return ver


def main() -> None:
    kind = (sys.argv[1] if len(sys.argv) > 1 else "patch").lower()
    ver = bump(kind)
    print(ver)


if __name__ == "__main__":
    main()
