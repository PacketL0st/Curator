#!/usr/bin/env python3
"""Mirror the Curator build into a sanitized LOCAL copy (no personal data).

The repo itself keeps the owner's PC details (the "Owner status" column in
SETUP.md, the personal extras and scheduled tasks in COMMANDS.md, the
"SteelSeries Sonar" tooltip in the GUI, the personal screenshot) and every
song / artist / playlist example. This script writes a separate folder with
those details scrubbed and every song example replaced by a clear placeholder
(`<song>`, `<artist>`, `<album>`, `<playlist>`, `<misheard song>` ...) so the
build can be handed out / distributed without naming what the owner listens to.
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
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MARKER = ".curator-clean-copy"
DEFAULT_OUT = Path.home() / "Curator-Clean"

# Never copied (checked on the relative path, posix style).
SKIP_DIR_NAMES = {".git", "__pycache__", ".pytest_cache", ".ruff_cache", "theme-previews",
                  "node_modules", "backups", "snapshots"}
SKIP_DIR_PREFIXES = ("curator/tools",)
SKIP_FILES = {
    "AGENT_NOTES.md",
    "curator/config.json",
    "curator/toastify-watch.ps1",
    MARKER,
}
SKIP_SUFFIXES = (".pyc", ".pyo", ".zip")
KEEP_HIDDEN = {".gitattributes", ".gitignore"}


def _skip(rel: Path) -> bool:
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
    if rel.parts[0] == "curator" and len(rel.parts) > 2 and rel.parts[1] == "edits":
        return rel.name != "example-plan.json"
    return False


# --------------------------------------------------------------------------- #
# Scrubbers (clean copy only - the repo keeps the originals)
# --------------------------------------------------------------------------- #
_WARNINGS: list[str] = []


def _warn(msg: str) -> None:
    _WARNINGS.append(msg)


def _tidy(text: str) -> str:
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"\n-{3,}\s*\Z", "\n", text)
    return text.strip("\n") + "\n"


def _drop_section(text: str, heading: str) -> tuple[str, bool]:
    out: list[str] = []
    skipping = False
    found = False
    for line in text.split("\n"):
        if line.startswith("## "):
            skipping = line.strip() == heading
            found = found or skipping
        if not skipping:
            out.append(line)
    return _tidy("\n".join(out)), found


def _drop_lines(text: str, prefixes: tuple[str, ...]) -> tuple[str, int]:
    out, dropped = [], 0
    for line in text.split("\n"):
        if any(line.startswith(p) for p in prefixes):
            dropped += 1
            continue
        out.append(line)
    return "\n".join(out), dropped


def _drop_table_column(text: str, header_cell: str) -> tuple[str, int]:
    """Remove the last column from every markdown table whose header names it."""
    out: list[str] = []
    in_table = False
    removed = 0
    for line in text.split("\n"):
        if line.startswith("|"):
            if header_cell in line:
                in_table = True
            if in_table:
                cells = line.rstrip().split("|")
                if len(cells) >= 3:
                    del cells[-2]
                    line = "|".join(cells)
                    removed += 1
        else:
            in_table = False
        out.append(line)
    return "\n".join(out), removed


def _replace_once(text: str, old: str, new: str, label: str) -> tuple[str, bool]:
    if old in text:
        return text.replace(old, new), True
    _warn(f"{label}: expected text not found")
    return text, False


def scrub_setup(text: str) -> str:
    text, _ = _replace_once(
        text,
        "The **Owner status** column is for this PC: what `w0kes` already has configured.\n\n",
        "",
        "SETUP.md owner-status note",
    )
    text, found = _drop_section(text, "## Personal extras - on your PC, not in the repo")
    if not found:
        _warn("SETUP.md: 'Personal extras' section not found")
    text, _ = _drop_lines(text, ("| `curator/toastify-watch.ps1` |",))
    text, removed = _drop_table_column(text, "Owner status")
    if not removed:
        _warn("SETUP.md: 'Owner status' column not found")
    text, _ = _replace_once(
        text,
        "The app icon (`curator/branding/curator.ico`, a recoloured Toastify icon) **is** in the\n"
        "repo by the owner's decision — used by the window, the shortcut and the docs.",
        "The app icon (`curator/branding/curator.ico`) is included in the repo.",
        "SETUP.md icon paragraph",
    )
    text, _ = _replace_once(
        text,
        "Everything else (mic, hold key, stats.fm, cloud STT, Toastify, shortcut, scheduled sync)\n"
        "is optional - see the tables above.",
        "Everything else (mic, hold key, stats.fm, cloud STT)\nis optional - see the tables above.",
        "SETUP.md optional line",
    )
    return _tidy(text)


def scrub_commands(text: str) -> str:
    text, found = _drop_section(text, "## Scheduled tasks")
    if not found:
        _warn("COMMANDS.md: 'Scheduled tasks' section not found")
    text, found = _drop_section(text, "## Additions")
    if not found:
        _warn("COMMANDS.md: 'Additions' section not found")
    text, _ = _drop_lines(text, (
        "- Toastify lives at",
        "- **If voice hears nothing:**",
        "`launch-curator.ps1` and `spotify-window.ps1` are now unused",
    ))
    text, _ = _replace_once(
        text,
        "works for any of your ~40 playlists by name",
        "works for any of your playlists by name",
        "COMMANDS.md playlist count",
    )
    text, _ = _replace_once(
        text,
        "Ask Bionic to change it — there are no resize handles.",
        "It is changed in the Theme panel's `window` field — there are no resize handles.",
        "COMMANDS.md window-size hint",
    )
    return _tidy(text)


def scrub_curator_gitignore(text: str) -> str:
    text, dropped = _drop_lines(text, (
        "toastify-watch.ps1",
        "# personal launcher (hardcodes local paths + Toastify)",
    ))
    if not dropped:
        _warn("curator/.gitignore: toastify-watch lines not found")
    return text


def scrub_gui(text: str) -> str:
    text, _ = _replace_once(
        text,
        "Pick your headset or SteelSeries Sonar here; Apply restarts the listener.",
        "Pick your headset or microphone here; Apply restarts the listener.",
        "curator_gui.py mic tooltip",
    )
    return text


def _placeholder_screenshot() -> bytes:
    """Neutral mock of the player card (Nebula Glass look, no real listening data)."""
    import io

    from PIL import Image, ImageDraw, ImageFont

    w, h = 600, 360
    panel, panel2 = "#15122B", "#221C3E"
    header, log_bg = "#0B0918", "#0C0A1B"
    text_c, muted, accent, accent2 = "#F6F3FF", "#BAB2DC", "#22D3EE", "#F472B6"
    ok, line_c = "#34D399", "#3a3566"
    img = Image.new("RGB", (w, h), "#07060F")
    d = ImageDraw.Draw(img)

    def font(size: int, bold: bool = False):
        try:
            return ImageFont.truetype("segoeuib.ttf" if bold else "segoeui.ttf", size)
        except OSError:
            return ImageFont.load_default()

    # soft nebula glow blobs behind the glass panels
    for cx, cy, r, col in ((40, 30, 150, (60, 45, 110)), (560, 330, 160, (40, 65, 95)),
                           (520, 20, 110, (90, 45, 80))):
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col)

    # header: clock callout left, title centred, window buttons right
    d.rectangle([0, 0, w, 40], fill=header)
    d.text((14, 6), "6:10 PM", fill=text_c, font=font(11, True))
    d.text((14, 24), "12/29/26", fill=muted, font=font(9))
    d.text((w // 2, 20), "Curator", fill=text_c, font=font(14), anchor="mm")
    d.ellipse([w - 92, 13, w - 78, 27], outline=muted)
    d.text((w - 58, 20), "\u2013", fill=muted, font=font(11), anchor="mm")
    d.text((w - 26, 20), "\u00d7", fill="#FB7185", font=font(11), anchor="mm")

    # player card
    d.rounded_rectangle([22, 46, w - 22, 166], radius=14, fill=panel, outline=line_c)
    d.rounded_rectangle([34, 56, 115, 137], radius=10, fill=panel2, outline=line_c)
    d.ellipse([66, 86, 78, 96], fill=muted)            # music note drawn from shapes
    d.rectangle([76, 68, 79, 90], fill=muted)
    d.polygon([(79, 68), (88, 72), (88, 78), (79, 75)], fill=muted)
    d.text((127, 56), "Track title", fill=text_c, font=font(15, True))
    d.text((127, 82), "Artist", fill=muted, font=font(10))
    # up next (far right)
    d.text((w - 34, 56), "Up Next... [1/2]", fill=muted, font=font(8), anchor="ra")
    d.text((w - 68, 72), "Next song", fill=text_c, font=font(9), anchor="ra")
    d.text((w - 68, 86), "Next artist", fill=muted, font=font(8), anchor="ra")
    d.rounded_rectangle([w - 60, 70, w - 34, 96], radius=4, fill=panel2, outline=line_c)
    # progress bar + needle + times
    x0, x1, y = 127, w - 74, 132
    d.rounded_rectangle([x0, y, x1, y + 4], radius=2, fill=text_c)
    nx = int(x0 + (x1 - x0) * 0.28)
    d.rectangle([nx - 1, y - 8, nx + 1, y + 4], fill="#000000")
    d.text((nx, y - 10), "1:07", fill=text_c, font=font(8), anchor="mb")
    d.text((w - 66, y + 2), "3:54", fill=text_c, font=font(9), anchor="lm")
    # toolbar: Mic, Cmds, Theme, Setup, Debug, Log + transport right
    bx = 34
    for label, col in (("Mic", accent2), ("Cmds", accent2), ("Theme", accent),
                       ("Setup", muted), ("Debug", accent2), ("Log", accent2)):
        bw = 38 + (8 if len(label) > 3 else 0)
        d.rounded_rectangle([bx, 145, bx + bw, 165], radius=3, fill=panel2, outline=line_c)
        d.text((bx + bw // 2, 155), label, fill=col, font=font(8), anchor="mm")
        bx += bw + 6
    ty = 155
    d.rectangle([w - 150, ty - 5, w - 148, ty + 5], fill=text_c)
    for tx in (w - 146, w - 138):
        d.polygon([(tx, ty), (tx + 7, ty - 5), (tx + 7, ty + 5)], fill=text_c)
    for tx in (w - 104, w - 96):
        d.rectangle([tx, ty - 5, tx + 3, ty + 5], fill=text_c)
    for tx in (w - 86, w - 78):
        d.polygon([(tx, ty - 5), (tx, ty + 5), (tx + 7, ty)], fill=text_c)
    d.rectangle([w - 68, ty - 5, w - 66, ty + 5], fill=text_c)

    # merged log + command shell: one panel, no divider, bottom rows fade gently
    d.rounded_rectangle([14, 164, w - 14, 356], radius=14, fill=log_bg, outline=accent2)

    def toward_bg(colour: str, factor: float) -> str:
        r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
        br, bg_, bb = (int(log_bg[i:i + 2], 16) for i in (1, 3, 5))
        return "#%02X%02X%02X" % (
            round(br + (r - br) * factor),
            round(bg_ + (g - bg_) * factor),
            round(bb + (b - bb) * factor),
        )

    rows = [("\u203a play a song", accent), ("  playing - result", ok),
            ("\u203a queue another song", accent), ("  queued", ok)]
    for i, (row, col) in enumerate(rows):
        fade = (0.0, 0.0, 0.10, 0.45)[i]
        d.text((36, 184 + i * 17), row, fill=toward_bg(col, 1.0 - fade), font=font(10))
    d.text((34, 336), "\u203a", fill=accent, font=font(12), anchor="lm")
    d.text((50, 336), "type a command", fill=muted, font=font(10), anchor="lm")
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


# --------------------------------------------------------------------------- #
# Song examples -> clearly marked placeholders (clean copy only)
# --------------------------------------------------------------------------- #
# Real song / artist / playlist examples in docs, comments, tests and the
# example recipe become angle-bracket placeholders: <song>, <artist>, <album>,
# <playlist>, <misheard song>, ... Same sentences, same assertions - the names
# are now obviously placeholders. Exact phrases first (some contain a generic
# word too), single examples last. Case-sensitive, applied in order, to every
# text file in the clean copy.
SONG_EXAMPLE_PHRASES = [
    # the example recipes: "artist - title" strings and a match by title
    ('"Tame Impala - Let It Happen"', '"<artist> - <song>"'),
    ('"Bad Omens - THE DEATH OF PEACE OF MIND"', '"<artist> - <song>"'),
    ('"match": "Midnight City"', '"match": "<song>"'),
    # a qualified (soundtrack) variant of a title
    ("Worth It (from Cyberpunk: Edgerunners 2)", "<song> (from <soundtrack>)"),
    ("Worth It (from Cyberpunk: Edgerunners)", "<song> (from <soundtrack>)"),
    # the two-titles test wants names long enough to really need clipping
    ('"I Never Stay In Love No Matter How Hard I Try"',
     '"<another long up-next song title placeholder here>"'),
    ('"play drive"', '"play <song>"'),
    ('"play:drive"', '"play:<song>"'),
    # the misheard-title example split over two source lines
    ('as "play\n    working"', 'as "play <misheard song>"'),
    # match helpers shown with generic words -> the same placeholders
    ('`"Artist - Title"`, `"Title"` or a fragment like `"midnight"`.',
     '`"<artist> - <song>"`, `"<song>"` or a fragment like `"<title fragment>"`.'),
    # README example line, with a legend for the placeholders
    ("Examples: `play sarcoma`, `play liked songs`, `queue artist killstation`,\n"
     "`volume 40`, `skip ahead 30`, `like this`, `mix 12 sarcoma`, `replay` (the last song\n"
     "again), `what did i play`, `undo`, `clear queue`, `commands` (shows every command).",
     "Examples (`<song>` = a track title, `<artist>` = an artist name):\n"
     "`play <song>`, `play liked songs`, `queue artist <artist>`, `volume 40`,\n"
     "`skip ahead 30`, `like this`, `mix 12 <song>`, `replay` (the last song again),\n"
     "`what did i play`, `undo`, `clear queue`, `commands` (shows every command)."),
]

SONG_EXAMPLE_TOKENS = [
    # the offline selftest's make-believe library: numbered so tracks stay distinct
    ("Queen & David Bowie", "<artist 1> & <artist 2>"),
    ("Bohemian Rhapsody", "<song 1>"),
    ("Under Pressure", "<song 2>"),
    ("Nightcall", "<song 3>"),
    ("Midnight City", "<song 4>"),
    ("Let It Happen", "<song 5>"),
    ("Kavinsky", "<artist 3>"),
    ("M83", "<artist 4>"),
    ("Tame Impala", "<artist 5>"),
    ("Queen", "<artist 1>"),
    ('"queen"', '"<artist 1>"'),
    # playlist names
    ("Late Night Drive", "<playlist name>"),
    ("Night Drive", "<playlist name>"),
    ("late night", "<playlist>"),
    # the owner's listening examples
    ("killstation", "<artist>"),
    ("kill station", "<artist>"),
    ("sarcoma", "<song>"),
    ("Corbin", "<artist>"),
    ("corbin", "<artist>"),
    ("Worth It", "<song>"),
    ("worth it", "<song>"),
    ('"with it"', '"<misheard song>"'),
    ("`with it`", "`<misheard song>`"),
    ("`in it`", "`<partial title>`"),
    ("play working", "play <misheard song>"),
    ("banana phone", "<nonsense>"),
    ("i,me,myself by g-eazy", "<song> by <artist>"),
    ("i,me,myself", "<song>"),
    ("g-eazy", "<artist>"),
    ("Roll With It", "<song>"),
    ("cyberpunk", "<soundtrack>"),
    # other examples used in tests and comments
    ("Nutcase", "<song>"),
    ("nutcase", "<song>"),
    ("Ryan Caraveo", "<artist>"),
    ("fireflies", "<song>"),
    ("currents", "<album>"),
    ("Bad Omens", "<artist>"),
    ("bad omens", "<artist>"),
    ("Faucet Failure", "<song>"),
    ("Nickelback", "<artist>"),
    # example Spotify ids
    ("4uLU6...", "<id>..."),
    ("4iV5W9uYEdYUVa79Axb7Rh", "<id>"),
]

# Anything from here still present after scrubbing is a missed example -> warning.
SONG_EXAMPLE_GUARD = (
    "sarcoma", "killstation", "kill station", "worth it", "corbin", "g-eazy",
    "i,me,myself", "banana phone", "nutcase", "fireflies", "bad omens", "midnight",
    "m83", "kavinsky", "nightcall", "tame impala", "let it happen", "bohemian rhapsody",
    "under pressure", "nickelback", "faucet failure", "ryan caraveo", "late night",
    "night drive", "roll with it", "cyberpunk", "edgerunners", "4ulu6", "4iv5w9",
    "play working", '"with it"', "`with it`", "`in it`", "currents", "never stay in love",
)

TEXT_SUFFIXES = {".md", ".py", ".json", ".txt", ".yml", ".yaml", ".toml", ".ps1",
                 ".cfg", ".ini"}
TEXT_NAMES = {".gitignore", ".gitattributes"}
_EXAMPLE_FILES: dict = {}


def _is_text_file(rel: Path) -> bool:
    return rel.suffix.lower() in TEXT_SUFFIXES or rel.name in TEXT_NAMES


def scrub_song_examples(text: str) -> "tuple[str, int]":
    """Replace real song/artist/playlist examples with <placeholder> names."""
    count = 0
    for old, new in SONG_EXAMPLE_PHRASES + SONG_EXAMPLE_TOKENS:
        hits = text.count(old)
        if hits:
            text = text.replace(old, new)
            count += hits
    return text, count


SCRUBBERS = {
    "SETUP.md": scrub_setup,
    "COMMANDS.md": scrub_commands,
    "curator/curator_gui.py": scrub_gui,
    "curator/.gitignore": scrub_curator_gitignore,
}
SCRUB_NOTES = {
    "SETUP.md": "owner-status column + personal extras removed",
    "COMMANDS.md": "scheduled tasks, additions, Toastify notes removed",
    "curator/curator_gui.py": "mic tooltip made generic (Sonar -> microphone)",
    "curator/.gitignore": "personal launcher (toastify-watch.ps1) entry removed",
    "docs/screenshot.png": "neutral placeholder mock (no real track data)",
}


def build(root: Path) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if _skip(rel):
            continue
        rp = rel.as_posix()
        if rp == "docs/screenshot.png":
            files[rp] = _placeholder_screenshot()
            continue
        data = path.read_bytes()
        if rp in SCRUBBERS or _is_text_file(rel):
            try:
                text = data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
            except UnicodeDecodeError:
                _warn(f"{rp}: not utf-8, copied unscrubbed")
            else:
                if rp in SCRUBBERS:
                    text = SCRUBBERS[rp](text)
                text, examples = scrub_song_examples(text)
                if examples:
                    _EXAMPLE_FILES[rp] = examples
                lowered = text.lower()
                for term in SONG_EXAMPLE_GUARD:
                    if term in lowered:
                        _warn(f"{rp}: song example left behind: {term!r}")
                data = text.encode("utf-8")
        files[rp] = data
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
    scrubbed = [rp for rp in files if rp in SCRUB_NOTES]
    print("  scrubbed (clean copy only):")
    for rp in scrubbed:
        print(f"    - {rp}: {SCRUB_NOTES[rp]}")
    if _EXAMPLE_FILES:
        total = sum(_EXAMPLE_FILES.values())
        detail = ", ".join(f"{rp} {n}" for rp, n in sorted(_EXAMPLE_FILES.items()))
        print(f"    - song examples -> <placeholders>: {total} replacements ({detail})")
    for w in _WARNINGS:
        print(f"  WARNING: {w} - check the scrubber in make_clean_copy.py")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the sanitized local copy of Curator.")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT,
                    help=f"destination folder (default: {DEFAULT_OUT})")
    ap.add_argument("--check", action="store_true", help="dry run - report only")
    args = ap.parse_args(argv)
    dest = args.out.resolve()
    if dest == ROOT or ROOT in dest.parents:
        print(f"error: refusing to write inside the repo ({dest})", file=sys.stderr)
        return 2
    files = build(ROOT)
    rc = sync(dest, files, args.check)
    if len(_WARNINGS) and not rc:
        rc = 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
