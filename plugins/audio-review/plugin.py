"""Group takes with similar loudness envelopes and register the comparison UI."""
from __future__ import annotations

import array
import math
import os
from pathlib import Path
import shutil
import subprocess

SAME_MUSIC = 0.8
SLOW_MAC_SECONDS = 20


def loudness_curve(path: Path) -> list[float]:
    ffmpeg = shutil.which("ffmpeg", path=f"{os.environ.get('PATH', '')}:/opt/homebrew/bin")
    if not ffmpeg:
        return []
    try:
        raw = subprocess.run(
            [ffmpeg, "-nostdin", "-v", "error", "-ss", "5", "-t", "40", "-i", str(path), "-ac", "1", "-ar", "4000", "-f", "s16le", "-"],
            capture_output=True, timeout=SLOW_MAC_SECONDS,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    pcm = array.array("h", raw[: len(raw) // 2 * 2])
    return [math.log10(1 + sum(map(abs, pcm[i : i + 200]))) for i in range(0, len(pcm) - 199, 200)]


def _pearson_r(x: list[float], y: list[float]) -> float:
    mx, my = sum(x) / len(x), sum(y) / len(y)
    dx, dy = [a - mx for a in x], [b - my for b in y]
    denom = math.sqrt(sum(a * a for a in dx) * sum(b * b for b in dy))
    return sum(a * b for a, b in zip(dx, dy)) / denom if denom else 0.0


def mark_same_music(root: Path, listed: list[dict]) -> None:
    curves = [(f, loudness_curve(root / f["rel"])) for f in listed if f["kind"] == "audio"]
    leaders: list[tuple[int, list[float]]] = []
    for f, curve in curves if len(curves) > 1 else []:
        if len(curve) < 60 or max(curve) - min(curve) < 0.1:
            continue
        for n, other in leaders:
            m = min(len(curve), len(other))
            if m > 0.9 * max(len(curve), len(other)) and _pearson_r(curve[:m], other[:m]) >= SAME_MUSIC:
                f["music"] = n
                break
        else:
            f["music"] = len(leaders) + 1
            leaders.append((f["music"], curve))


def register(registry):
    registry.describe_attachments.append(mark_same_music)
    registry.assets.extend(Path(__file__).with_name(name) for name in ("review.css", "review.js"))
