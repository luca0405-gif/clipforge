"""Lohnt sich ein fertiger Twitch-Clip? Messwerte, die über verschiedene Clips hinweg vergleichbar sind.

Der Viralitäts-Score misst jeden Clip an seinem eigenen lautesten Moment und eignet sich deshalb nur, um Stellen
innerhalb eines Videos zu vergleichen. Hier zählt vor allem, wie viele Zuschauer dieselbe Szene geclippt haben,
dazu Reaktionen im Ton und Sprechtempo. Lange Stille wertet ab. Aufrufe zählen nicht.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .audio_events import count_events
from .signals import HYPE_WORDS
from .virality import LAUGH

QUIET_DB = 20.0  # so weit unter dem lauten Teil des Clips gilt eine Sekunde ohne Sprache als still
MAX_GAP = 7  # Sekunden Stille am Stück mitten im Clip
MAX_QUIET = 0.35
MIN_SCORE = 35.0
WEIGHTS = {"echo": 0.45, "reaction": 0.25, "pace": 0.15, "punch": 0.15}


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def segments(pdir: Path) -> list[dict]:
    return _read(pdir / "transcript.json", {}).get("segments") or []


def active_seconds(loudness: list[float], words: list[dict], duration: float) -> np.ndarray:
    """Pro Sekunde: passiert hörbar etwas (Sprache oder Ton nahe am Pegel des Clips)?"""
    n = max(1, int(np.ceil(duration)))
    lv = np.full(n, -90.0)
    src = np.asarray(loudness[:n], dtype=np.float64)
    lv[: src.size] = src
    active = lv > max(-60.0, float(np.percentile(lv, 95)) - QUIET_DB)
    for w in words:
        active[int(max(0, w["start"])): int(np.ceil(min(n, w["end"])))] = True
    return active


def longest_gap(active: np.ndarray) -> int:
    best = run = 0
    for a in active:
        run = 0 if a else run + 1
        best = max(best, run)
    return best


def trim(active: np.ndarray, duration: float) -> tuple[float, float]:
    """Stillen Anfang und stilles Ende weglassen; unter 2 Sekunden lohnt der Schnitt nicht."""
    on = np.flatnonzero(active)
    if not on.size:
        return 0.0, duration
    start, end = max(0.0, float(on[0]) - 0.5), min(duration, float(on[-1]) + 2.0)
    start = start if start >= 2 else 0.0
    end = end if duration - end >= 2 else duration
    return (start, end) if end - start >= 5 else (0.0, duration)


def rate(pdir: Path, duration: float, echoes: int) -> dict:
    """→ {score 0–100, keep, start, end, reasons[]}; echoes = weitere Clips derselben Szene."""
    loud = _read(pdir / "audio.json", {}).get("loudness") or []
    spoken = segments(pdir)
    events = _read(pdir / "audio_events.json", {})
    words = [w for s in spoken for w in (s.get("words") or [{"start": s["start"], "end": s["end"], "word": s.get("text", "")}])]
    active = active_seconds(loud, words, duration)
    start, end = trim(active, duration)
    inner = active[int(start): int(np.ceil(end))]
    length = max(1.0, end - start)
    gap, quiet = longest_gap(inner), 1 - float(inner.mean())
    text = " ".join(w["word"] for w in words)
    ev = {k: count_events(events.get(k) or [], start, end) for k in ("laugh", "scream", "cheer")}
    hits = 2 * max(ev["laugh"], len(LAUGH.findall(text))) + ev["scream"] + ev["cheer"] + 0.5 * len(HYPE_WORDS.findall(text))
    lv = np.asarray(loud, dtype=np.float64)
    punch = float(np.max(lv) - np.median(lv)) if lv.size else 0.0
    parts = {"echo": 1 - 0.75 ** echoes, "reaction": min(1.0, hits / (4 * length / 30)),
             "pace": min(1.0, len(words) / length / 2.5), "punch": min(1.0, max(0.0, punch - 4) / 10)}
    score = 100 * sum(WEIGHTS[k] * v for k, v in parts.items()) * (1 - 0.5 * quiet)
    reasons = []
    if echoes:
        reasons.append(f"{echoes} weitere{'r' if echoes == 1 else ''} Clip{'s' if echoes > 1 else ''} derselben Szene")
    reasons += [f"{ev[k]}× {label}" for k, label in (("laugh", "Lachen"), ("scream", "Schreien"), ("cheer", "Jubel")) if ev[k]]
    if gap >= MAX_GAP:
        reasons.append(f"{gap} s Stille")
    keep = score >= MIN_SCORE and gap < MAX_GAP and quiet <= MAX_QUIET
    return {"score": round(score, 1), "keep": keep, "start": round(start, 2), "end": round(end, 2), "reasons": reasons,
            "parts": {k: round(v, 2) for k, v in parts.items()}}
