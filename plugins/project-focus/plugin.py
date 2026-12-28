"""Ask the local project manager which checkout should win a priority tie."""
import json
import os
from pathlib import Path
import subprocess


def focus(cwd, client):
    if client == "board":
        tool = Path(os.environ.get("BOARD_MANAGE", "~/.local/bin/jolly-manage")).expanduser()
    else:
        tool = Path(os.environ.get("SIMQ_MANAGE", ""))
    if not tool.is_file():
        return False
    result = subprocess.run([str(tool), "--of", str(cwd)], capture_output=True, text=True, timeout=2)
    return result.returncode == 0 and bool((json.loads(result.stdout) or {}).get("focus"))


def register(registry):
    registry.project_priority.append(focus)
