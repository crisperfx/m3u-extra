#!/usr/bin/env python3
"""Houd alleen de laatste N tracked extension dev-zips in git, verwijder de rest uit git (blijft op schijf staan).

Gebruikt `git rm --cached`, zodat de zip-bestanden op schijf blijven bestaan maar niet langer in de repo zitten.

Usage:
    python scripts/cleanup_dev_zips.py [--keep 5] [--dry-run]
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ZIP_RE = re.compile(r"CrisperfxStreamStudio-(\d+(?:\.\d+)*)-dev\.zip$")


def parse_version(name: str):
    m = ZIP_RE.search(name)
    if not m:
        return None
    return tuple(int(part) for part in m.group(1).split("."))


def tracked_dev_zips() -> list[tuple[float, tuple[int, ...], str]]:
    """Lijst met tracked dev-zips: [(mtime, versie-tuple, pad_relatief), ...] gesorteerd op tijd (nieuwst eerst)."""
    result = subprocess.run(
        ["git", "ls-files", "extension/CrisperfxStreamStudio-*-dev.zip"],
        capture_output=True,
        text=True,
        check=True,
        cwd=ROOT,
    )
    zips = []
    for line in result.stdout.splitlines():
        path = line.strip()
        if not path:
            continue
        version = parse_version(path)
        if version is None:
            continue
        full = ROOT / path
        mtime = full.stat().st_mtime if full.exists() else 0
        zips.append((mtime, version, path))
    zips.sort(key=lambda item: item[0], reverse=True)
    return zips


def main() -> int:
    ap = argparse.ArgumentParser(description="Keep only the last N tracked extension dev zips in git.")
    ap.add_argument("--keep", type=int, default=5, help="Aantal zips dat in git overblijft")
    ap.add_argument("--dry-run", action="store_true", help="Alleen laten zien wat er zou gebeuren")
    args = ap.parse_args()

    zips = tracked_dev_zips()

    if len(zips) <= args.keep:
        print(f"nothing to delete ({len(zips)} tracked zips, keep {args.keep})")
        for _, _, p in zips:
            print(f"  [KEEP] {p}")
        return 0

    to_keep = {p for _, _, p in zips[: args.keep]}
    to_delete = [p for _, _, p in zips[args.keep :]]

    print(f"keeping {len(to_keep)} zips in git, removing {len(to_delete)} from git (files stay on disk):")
    for mtime, version, p in zips:
        mark = "KEEP" if p in to_keep else "REMOVE FROM GIT"
        version_str = ".".join(str(v) for v in version)
        print(f"  [{mark}] {p}  (version {version_str})")

    if args.dry_run:
        return 0

    for p in to_delete:
        subprocess.run(["git", "rm", "--cached", p], check=True, cwd=ROOT)
        print(f"removed from git: {p}")

    print("\nDone. The zip files remain on disk; they are no longer tracked in git.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
