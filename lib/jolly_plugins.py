"""Explicit, local registration for bundled Jolly plugins. No checkout discovery."""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from functools import lru_cache
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Callable

ROOT = Path(__file__).resolve().parents[1] / "plugins"
CONFIG = Path.home() / ".config/jolly/plugins.json"
# Keep existing behavior on upgrade when no explicit selection has been saved.
LEGACY = ("project-focus", "session-profile", "pipeline-render", "audio-review")
BUNDLED = LEGACY  # Add future opt-in plugins to BUNDLED only.


@dataclass
class Registry:
    before_share: list[Callable] = field(default_factory=list)
    describe_attachments: list[Callable[[Path, list[dict]], None]] = field(default_factory=list)
    share_arguments: list[Callable[[argparse.ArgumentParser], None]] = field(default_factory=list)
    settings: dict[str, Callable[[str], None]] = field(default_factory=dict)
    assets: list[Path] = field(default_factory=list)
    project_priority: list[Callable[[str, str], bool]] = field(default_factory=list)
    job_limits: list[Callable[[str], tuple[float, float] | None]] = field(default_factory=list)
    job_finished: list[Callable[[dict, int, float], None]] = field(default_factory=list)

    def validate_share(self, **context) -> str:
        # A rejection or exception must stop staging, even if earlier hooks allowed it.
        return "\n".join(note for hook in self.before_share if (note := hook(**context)))

    def focused(self, cwd, client: str) -> bool:
        return any(self.advisory(self.project_priority, cwd, client))

    def limits(self, label):
        for result in self.advisory(self.job_limits, label):
            if result is not None:
                try:
                    wait, run = result
                    if wait >= 0 and run >= 0:
                        return wait, run
                except (ValueError, TypeError):
                    pass
                print("jolly: ignoring invalid job limits", file=sys.stderr)
        return float("inf"), float("inf")

    def finished(self, job, code, ended):
        for _ in self.advisory(self.job_finished, job, code, ended):
            pass

    def advisory(self, hooks, *args):
        for hook in hooks:
            try:
                yield hook(*args)
            except Exception as exc:
                print(f"jolly: {hook.__module__}.{hook.__name__}: {exc}", file=sys.stderr)


def selection(path: Path = CONFIG) -> list[str]:
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        return list(LEGACY)
    except (OSError, ValueError) as exc:
        raise SystemExit(f"jolly: cannot read {path}: {exc}") from exc
    names = data.get("enabled") if isinstance(data, dict) else None
    if (not isinstance(names, list) or any(name not in BUNDLED for name in names)
            or len(set(names)) != len(names)):
        raise SystemExit(f"jolly: {path} requires an enabled list of unique bundled names: {BUNDLED}")
    return names


def load(names: list[str]) -> Registry:
    registry = Registry()
    for name in names:
        if name not in BUNDLED:
            raise SystemExit(f"jolly: unknown plugin {name}")
        file = ROOT / name / "plugin.py"
        try:
            spec = importlib.util.spec_from_file_location("jolly_" + name.replace("-", "_"), file)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            module.register(registry)
        except Exception as exc:
            raise SystemExit(f"jolly: cannot load {file}: {exc}") from exc
    return registry


@lru_cache(maxsize=1)
def active() -> Registry:
    return load(selection())


def configure(args, *, existing_board: bool) -> int:
    names = selection()
    if args.action == "list":
        for name in BUNDLED:
            print(name, "enabled" if name in names else "disabled")
        if not BUNDLED:
            print("No bundled plugins")
        return 0
    if args.action == "doctor":
        registry = load(names)
        for path in registry.assets:
            path.read_bytes()
        print(f"Loaded {len(names)} plugins. Configuration: {CONFIG}")
        return 0
    if args.action == "init":
        if CONFIG.exists():
            raise SystemExit(f"jolly: refusing to overwrite {CONFIG}")
        names = list(LEGACY) if existing_board else []
    elif args.action == "enable":
        if args.name not in names:
            names.append(args.name)
    elif args.name in names:
        names.remove(args.name)
    load(names)
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=CONFIG.parent, delete=False) as temp:
        json.dump({"enabled": names}, temp, indent=2)
        temp.write("\n")
    try:
        if args.action == "init":
            os.link(temp.name, CONFIG)  # Never replace a concurrent init.
        else:
            os.replace(temp.name, CONFIG)
    finally:
        Path(temp.name).unlink(missing_ok=True)
    print(f"Saved {CONFIG}. Enabled: {names}. Restart running services to apply changes.")
    return 0


def add_parser(sub):
    actions = sub.add_parser("plugin", help="manage bundled plugins").add_subparsers(dest="action", required=True)
    actions.add_parser("list")
    actions.add_parser("doctor")
    actions.add_parser("init", help="keep legacy plugins for an existing board or start empty for a new board")
    for action in ("enable", "disable"):
        actions.add_parser(action).add_argument("name", choices=BUNDLED)
