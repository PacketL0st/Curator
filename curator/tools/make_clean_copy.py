#!/usr/bin/env python3
"""Mirror the tracked Curator build into a LOCAL clean copy.

The repo itself carries no personal data (song, artist and playlist names are
placeholders; secrets, config, tokens, snapshots and backups are git-ignored),
so the clean copy is simply every tracked file in the repository. Git is used
to list them when available, so ignored local state can never leak in; without
git it falls back to a small skip list.

It is not a git repo and it never updates itself: re-run this script after any
build change.

Usage:
    py -3 curator/tools/make_clean_copy.py             # sync to ~/Curator-Clean
    py -3 curator/tools/make_clean_copy.py --out D:\\Curator-Clean
    py -3 curator/tools/make_clean_copy.py --check     # dry run, write nothing

The clean copy is generated output - edit the repo, then re-run this script.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MARKER = ".curator-clean-copy"
DEFAULT_OUT = Path.home() / "Curator-Clean"

# Never copied when git is unavailable (checked on the relative path, posix style).
SKIP_DIR_NAMES = {".git", "__pycache__", ".pytest_cache", ".ruff_cache", "theme-previews",
                  "node_modules", "backups", "snapshots", ".venv", "build"}
SKIP_DIR_PREFIXES = ("curator/tools", "installer/Output")
SKIP_FILES = {
    "AGENT_NOTES.md",
    "curator/config.json",
    "Curator.lnk",
    "install.log",
    MARKER,
}
SKIP_SUFFIXES = (".pyc", ".pyo", ".zip", ".ps1")
KEEP_HIDDEN = {".gitattributes", ".gitignore"}


def _git_files(root: Path) -> list[str] | None:
    """Tracked files from git, or None when git is unavailable."""
    git = shutil.which("git")
    if not git:
        for candidate in (Path(r"C:\Program Files\Git\cmd\git.exe"),
                          Path(r"C:\Program Files\Git\bin\git.exe")):
            if candidate.exists():
                git = str(candidate)
                break
    if not git:
        return None
    try:
        out = subprocess.run(
            [git, "-C", str(root), "ls-files", "-z"],
            capture_output=True, check=True, timeout=30,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    names = [n for n in out.decode("utf-8", "replace").split("\0") if n]
    return names or None


def _fallback_skip(rel: Path) -> bool:
    rp = rel.as_posix()
    name = rel.name.lower()
    if any(part in SKIP_DIR_NAMES for part in rel.parts[:-1]):
        return True
    if any(rp == p or rp.startswith(p + "/") for p in SKIP_DIR_PREFIXES):
        return True
    if rp in SKIP_FILES:
        return True
    if name.endswith(SKIP_SUFFIXES):
        return True
    if "token" in name:
        return True
    if rel.name.startswith(".") and rel.name not in KEEP_HIDDEN and len(rel.parts) == 1:
        return True
    return False


def build(root: Path) -> dict[str, bytes]:
    """Every tracked file, as {posix relative path: bytes}."""
    tracked = _git_files(root)
    files: dict[str, bytes] = {}
    if tracked is not None:
        for rp in tracked:
            path = root / rp
            if not path.is_file():
                continue
            if rp.startswith("curator/tools/") or rp.startswith("installer/Output/"):
                continue
            files[rp] = path.read_bytes()
        return files

    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if _fallback_skip(rel):
            continue
        files[rel.as_posix()] = path.read_bytes()
    return files


def sync(dest: Path, files: dict[str, bytes], check: bool) -> int:
    marker = dest / MARKER
    if dest.exists():
        if not dest.is_dir():
            print(f"error: {dest} exists and is not a folder", file=sys.stderr)
            return 2
        if any(dest.iterdir()) and not marker.exists():
            print(f"error: refusing to overwrite {dest}: it is not empty and has no "
                  f"{MARKER} marker (pick an empty/new folder with --out)", file=sys.stderr)
            return 2

    written, updated, unchanged, removed = [], [], [], []
    for rp, data in files.items():
        target = dest / rp
        if target.exists():
            if target.read_bytes() == data:
                unchanged.append(rp)
                continue
            updated.append(rp)
        else:
            written.append(rp)
        if not check:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)

    if dest.exists():
        for path in sorted(dest.rglob("*")):
            if path.is_file():
                rp = path.relative_to(dest).as_posix()
                if rp == MARKER or rp in files:
                    continue
                removed.append(rp)
                if not check:
                    path.unlink()
        if not check:
            for path in sorted(dest.rglob("*"), reverse=True):
                if path.is_dir():
                    try:
                        path.rmdir()
                    except OSError:
                        pass

    if not check:
        marker.write_text(
            "Generated by curator/tools/make_clean_copy.py - do not edit files in this folder;\n"
            "edit the repo and re-run the script.\n", encoding="utf-8")

    verb = "would " if check else ""
    print(f"Curator clean copy -> {dest}{' (dry run)' if check else ''}")
    print(f"  {len(files)} files: {len(written)} new, {len(updated)} updated, {len(unchanged)} unchanged")
    if written:
        print(f"  {'would add' if check else 'added'}: {', '.join(written)}")
    if updated:
        print(f"  {'would update' if check else 'updated'}: {', '.join(updated)}")
    if removed:
        print(f"  {verb}removed stale: {', '.join(removed)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the clean local copy of Curator.")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT,
                    help=f"destination folder (default: {DEFAULT_OUT})")
    ap.add_argument("--check", action="store_true", help="dry run - report only")
    args = ap.parse_args(argv)
    dest = args.out.resolve()
    if dest == ROOT or ROOT in dest.parents:
        print(f"error: refusing to write inside the repo ({dest})", file=sys.stderr)
        return 2
    files = build(ROOT)
    return sync(dest, files, args.check)


if __name__ == "__main__":
    raise SystemExit(main())
