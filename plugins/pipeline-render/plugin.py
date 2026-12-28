"""Check delivery holds and pipeline provenance before any files are staged."""
from __future__ import annotations

from pathlib import Path
import sqlite3
import sys
import zipfile

WAV_SUFFIXES = (".wav", ".wave")
SOUND_SUFFIXES = {
    *WAV_SUFFIXES, ".flac", ".mp3", ".m4a", ".aac", ".opus", ".ogg", ".aif", ".aiff", ".caf", ".w64",
    ".mp4", ".m4v", ".mov", ".mkv", ".webm", ".zip", ".tar", ".tgz", ".gz", ".7z", ".rar",
}

def wav_origin(f) -> str:
    if f.read(12)[8:] != b"WAVE":
        return ""
    while len(head := f.read(8)) == 8:
        size = int.from_bytes(head[4:], "little")
        if head[:4] == b"LIST" and size < 1 << 20:
            body = f.read(size + (size & 1))
            at = 4 if body[:4] == b"INFO" else len(body)
            while at + 8 <= len(body):
                n = int.from_bytes(body[at + 4 : at + 8], "little")
                if body[at : at + 4] == b"ARCM":
                    return body[at + 8 : at + 8 + n].rstrip(b"\0").decode("utf-8", "replace")
                at += 8 + n + (n & 1)
        else:
            f.seek(size + (size & 1), 1)
    return ""


def mix_origin(path: Path) -> str:
    if path.suffix.lower() not in WAV_SUFFIXES:
        return ""
    with path.open("rb") as f:
        return wav_origin(f)


def refuse_mix_hold(conn: sqlite3.Connection, raw_paths: list[str], to_val: str | None, why: str | None, operator: str) -> None:
    if not raw_paths or (why or "").strip():
        return
    row = conn.execute("SELECT value FROM settings WHERE key = 'mix_hold'").fetchone()
    reason = (row["value"] if row else "").strip()
    if not reason:
        return
    to_set = {x.strip().lower().lstrip("@") for x in (to_val or "").split(",") if x.strip()}
    if to_set and operator not in to_set:
        return
    audio = []
    for raw in raw_paths:
        root = Path(raw).expanduser()
        for f in sorted(root.rglob("*")) if root.is_dir() else [root]:
            if f.is_file() and not f.name.startswith("._") and f.suffix.lower() in SOUND_SUFFIXES:
                audio.append(f.name)
    if audio:
        sys.exit(
            f"board: mixes for @{operator} are on hold while important pipeline render fixes are unmerged ({reason}).\n"
            f"Blocked: {', '.join(audio[:5])}{'...' if len(audio) > 5 else ''}\n"
            f'Land those fixes on main first, then clear with: board setting mix_hold ""'
        )


def refuse_hand_mixes(raw_paths: list[str], why: str | None) -> str:
    found = []
    for raw in raw_paths:
        root = Path(raw).expanduser()
        for f in sorted(root.rglob("*")) if root.is_dir() else [root]:
            if not f.is_file() or f.name.startswith("._"):
                continue
            if zipfile.is_zipfile(f):
                with zipfile.ZipFile(f) as z:
                    for name in z.namelist():
                        if Path(name).suffix.lower() in SOUND_SUFFIXES:
                            with z.open(name) as inner:
                                found.append((f"{f.name}/{name}", wav_origin(inner) if name.lower().endswith(WAV_SUFFIXES) else ""))
            elif f.suffix.lower() in SOUND_SUFFIXES:
                found.append((f.name, mix_origin(f)))
    found = [f"{name}: {origin or 'does not say pipeline render made it'}" for name, origin in found if origin.split(",")[0] != "pipeline render"]
    if not found:
        return ""
    if not (why or "").strip():
        sys.exit(
            "board: not straight from pipeline render, so not shared:\n  " + "\n  ".join(found)
            + '\nPut the change in the goal and run pipeline render again, or say what this is with --not-a-mix "WHY"; The recipient sees that line.'
        )
    return f"By hand: {why.strip()}"


def validate_hold(value):
    if len(value) > 300:
        raise ValueError("Up to 300 characters")


def before_share(*, conn, paths, to, args, operator):
    refuse_mix_hold(conn, paths, to, args.not_a_mix, operator)
    return refuse_hand_mixes(paths, args.not_a_mix)


def add_arguments(parser):
    parser.add_argument("--not-a-mix", metavar="WHY")


def register(registry):
    registry.before_share.append(before_share)
    registry.settings["mix_hold"] = validate_hold
    registry.share_arguments.append(add_arguments)
