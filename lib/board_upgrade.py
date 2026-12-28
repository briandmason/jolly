"""Offline upgrade checks and backups. Never call board.connect before the snapshot."""
from __future__ import annotations

from contextlib import closing
import fcntl
import getpass
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile

CONFIG = Path.home() / ".config/jolly"
FILES = ("operator.json", "plugins.json", "migrations.json")


def operator(db):
    from jolly_identity import identity
    path = CONFIG / "operator.json"
    handle, name = identity("ben" if db.exists() else getpass.getuser())
    if not path.exists():
        atomic_json(path, {"handle": handle, "display_name": name})


def plugins(db):
    import jolly_plugins
    path = CONFIG / "plugins.json"
    names = jolly_plugins.selection(path) if path.exists() or db.exists() else []
    registry = jolly_plugins.load(names)
    for asset in registry.assets:
        asset.read_bytes()
    if not path.exists():
        atomic_json(path, {"enabled": names})


STEPS = (("001-operator", operator), ("002-plugins", plugins))


def read_config(path):
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    if not isinstance(data, dict):
        raise ValueError(f"expected a JSON object in {path}")
    return data


def atomic_json(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as tmp:
        json.dump(data, tmp, indent=2)
        tmp.write("\n")
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, path)


def verify(db):
    if db.exists():
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
            if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError(f"SQLite integrity check failed: {db}")
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"posts", "boards"} <= tables:
                raise ValueError(f"not a board database: {db}")
    for name in FILES:
        read_config(CONFIG / name)


def snapshot(db):
    root = db.parent / "upgrade-backups"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    dest = Path(tempfile.mkdtemp(dir=root, prefix="before-"))
    if db.exists():
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(dest / "board.db")) as copy:
                source.backup(copy)
        verify(dest / "board.db")
    for name in FILES:
        if (CONFIG / name).exists():
            shutil.copy2(CONFIG / name, dest / name)
    atomic_json(dest / "manifest.json", {"database": str(db.resolve()), "config": str(CONFIG),
                                         "files": sorted(p.name for p in dest.iterdir())})
    print(f"Verified backup: {dest}", flush=True)
    return dest


def pending():
    done = read_config(CONFIG / "migrations.json").get("completed", [])
    if not isinstance(done, list) or done != [name for name, _ in STEPS][:len(done)]:
        raise ValueError("unrecognized migration history, check the installed release")
    for step, name in (("001-operator", "operator.json"), ("002-plugins", "plugins.json")):
        if step in done and not (CONFIG / name).is_file():
            raise ValueError(f"missing {name} after {step}, restore the saved configuration")
    return done, STEPS[len(done):]


def run(db, *, check=False, backup=False, doctor=False):
    if check or doctor:
        verify(db)
        _, todo = pending()
        if doctor and not todo:
            import jolly_plugins
            for asset in jolly_plugins.active().assets:
                asset.read_bytes()
        print(f"Database: {db} ({'healthy' if db.exists() else 'new'})")
        print("Pending:", ", ".join(name for name, _ in todo) or "none")
        return int(doctor and bool(todo))
    CONFIG.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (CONFIG / "upgrade.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        verify(db)
        done, todo = pending()
        if backup or todo:
            snapshot(db)
        if backup:
            return 0
        for name, apply in todo:
            apply(db)
            verify(db)
            done.append(name)
            atomic_json(CONFIG / "migrations.json", {"completed": done})
            print("Applied", name)
        print("Up to date")
    return 0
