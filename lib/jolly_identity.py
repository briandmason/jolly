"""Human operator shared by the board and transcript readers."""
import json
import os
from pathlib import Path
import re

FILE = Path.home() / ".config/jolly/operator.json"


def identity(default):
    try:
        saved = json.loads(FILE.read_text())
    except FileNotFoundError:
        saved = {}
    except (OSError, ValueError) as exc:
        raise SystemExit(f"cannot read {FILE}: {exc}") from exc
    if not isinstance(saved, dict) or (FILE.exists() and not all(
            isinstance(saved.get(k), str) and saved[k].strip() for k in ("handle", "display_name"))):
        raise SystemExit(f"invalid operator configuration in {FILE}")
    override = os.getenv("JOLLY_USER", "").strip()
    handle = (override or saved.get("handle", default)).removeprefix("@").lower()
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9_.-]*[a-z0-9])?", handle):
        raise SystemExit("Set JOLLY_USER to a handle starting and ending with a letter or digit")
    name = os.getenv("JOLLY_DISPLAY_NAME", "").strip() or (
        handle.capitalize() if override else saved.get("display_name", handle.capitalize()))
    if not name.isprintable():
        raise SystemExit("JOLLY_DISPLAY_NAME must be a single printable line")
    return handle, name


USER, NAME = identity("ben")
NAME_RE = re.escape(NAME)
OPERATOR_RE = rf"(?:{re.escape(USER)}|{NAME_RE})"
