"""Release boundaries for automatic updates and explicitly selected local tags."""
from __future__ import annotations

import re
import subprocess
import sys


def version(text):
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", text):
        raise RuntimeError(f"invalid Jolly version: {text!r}")
    return tuple(map(int, text.split(".")))


def git(repo, *args):
    result = subprocess.run(["git", "-C", str(repo), *args], text=True, capture_output=True, timeout=90)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"git {args[0]} failed")
    return result.stdout.strip()


def target(repo, requested=None):
    """Pin the commit we checked. Never merge a moving branch name."""
    if git(repo, "branch", "--show-current") != "main" or git(repo, "status", "--porcelain"):
        raise RuntimeError("updates require a clean main checkout")
    current = version(git(repo, "show", "HEAD:VERSION"))
    if requested is not None:
        version(requested)
        git(repo, "fetch", "--no-tags", "origin", f"refs/tags/v{requested}")
        ref = "FETCH_HEAD"
    else:
        git(repo, "fetch", "origin", "main")
        ref = "origin/main"
    commit = git(repo, "rev-parse", ref + "^{commit}")
    candidate = version(git(repo, "show", commit + ":VERSION"))
    if requested is not None and candidate != version(requested):
        raise RuntimeError("release tag and VERSION disagree")
    if candidate < current or candidate[0] > current[0] + 1:
        raise RuntimeError("refusing downgrade or skipped major release")
    if candidate[0] != current[0] and requested is None:
        raise RuntimeError("major upgrade requires a local board self-update --to X.Y.Z on each host")
    git(repo, "merge-base", "--is-ancestor", "HEAD", commit)
    return commit


def install_tag(repo, requested, check):
    commit = target(repo, requested)
    print(f"Target v{requested} at {commit}. Previous HEAD: {git(repo, 'rev-parse', 'HEAD')}", flush=True)
    def board(*args):
        subprocess.run([sys.executable, str(repo / "bin/board"), *args], cwd=repo, check=True)
    board("upgrade", "--check")
    if check:
        return
    board("upgrade", "--backup")
    git(repo, "merge", "--ff-only", commit)
    # A failed migration leaves the pre-upgrade snapshot and never restarts services.
    board("upgrade")
    board("doctor")
    subprocess.run(["/bin/bash", "install.sh"], cwd=repo, check=True)
    print("Upgrade verified. Restart services after all peers are ready.")
