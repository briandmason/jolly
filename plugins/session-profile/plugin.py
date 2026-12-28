"""Optional local session history used for estimates and completion records."""
from functools import lru_cache
import importlib.util
import os
from pathlib import Path


@lru_cache(maxsize=1)
def profile():
    file = Path(os.environ.get("SIMQ_SESSION_PROFILE", "~/.local/lib/session_profile.py")).expanduser()
    if not file.is_file():
        return None
    spec = importlib.util.spec_from_file_location("session_profile", file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def limits(label):
    provider = profile()
    if provider is not None:
        return provider.simq_limits(label)


def finish(job, code, ended):
    provider = profile()
    if provider is not None:
        provider.record_simq(job, code, ended)


def register(registry):
    registry.job_limits.append(limits)
    registry.job_finished.append(finish)
