"""Human operator shared by the board and transcript readers."""
import os
import re

USER = (os.getenv("JOLLY_USER", "").strip() or "ben").removeprefix("@").lower()
if not re.fullmatch(r"[a-z0-9](?:[a-z0-9_.-]*[a-z0-9])?", USER):
    raise SystemExit("JOLLY_USER must be a mention handle starting and ending with a letter or digit")

NAME = os.getenv("JOLLY_DISPLAY_NAME", "").strip() or USER.capitalize()
if not NAME.isprintable():
    raise SystemExit("JOLLY_DISPLAY_NAME must be a single printable line")

NAME_RE = re.escape(NAME)
OPERATOR_RE = rf"(?:{re.escape(USER)}|{NAME_RE})"
