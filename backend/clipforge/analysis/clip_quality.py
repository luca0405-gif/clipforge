"""Ist ein fertiger Twitch-Clip lustig? Messwerte, die über verschiedene Clips hinweg vergleichbar sind.

Der Viralitäts-Score misst jeden Clip an seinem eigenen lautesten Moment und eignet sich deshalb nur, um Stellen
innerhalb eines Videos zu vergleichen. Hier zählt vor allem, ob gelacht wird (im Ton erkannt), dazu ein wenig, ob
gesprochen wird, wie laut es für diesen Kanal wird und plötzliche Ausbrüche. Trockener Humor ohne Lacher bleibt so
unerkannt; ein Hinweis darauf sind nur Clip-Namen der Zuschauer wie „ich kann nicht mehr 😂“. Wie viele Zuschauer dieselbe Szene geclippt haben, hilft beim Finden
(clip_feed), sagt über den Inhalt aber wenig und zählt deshalb kaum. Aufrufe zählen nicht.

Gewichte und Grenze sind an den Messwerten von 28 Clips der fünf Kanäle eingestellt (22.12.2026).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np

from .audio_events import count_events

QUIET_DB = 20.0  # so weit unter dem lauten Teil des Clips gilt eine Sekunde ohne Sprache als still
MAX_GAP = 4  # Sekunden Stille am Stück mitten im Clip
MAX_QUIET = 0.2
MIN_SCORE = 50.0
CLEAR_LAUGH = 0.5  # so sicher muss die deutlichste Lach-Sekunde sein, sonst fehlt der Höhepunkt
MIN_TALK = 0.65  # rund ein Wort pro Sekunde, sonst versteht man die Szene nicht
MIN_LAUGH = 0.25  # ohne erkennbares Lachen (oder Hinweis im Namen) kein Vorschlag
WEIGHTS = {"laugh": 0.65, "loud": 0.10, "talk": 0.10, "burst": 0.08, "echo": 0.07}
FUNNY = re.compile(r"\b(lach\w*|gelach\w*|lustig\w*|witz\w*|haha\w*|hehe\w*|lo+l|lmf?ao|xd+|kek\w*|lul\w*|rofl|comedy|funny|"
                   r"ich kann nicht mehr)\b|😂|🤣|😹|💀", re.IGNORECASE)


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def segments(pdir: Path) -> list[dict]:
    return _read(pdir / "transcript.json", {}).get("segments") or []


def _unit(x: float) -> float:
    return min(1.0, max(0.0, x))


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


def peak(pdir: Path) -> float | None:
    """Lauteste Sekunde des Clips in dBFS."""
    loud = _read(pdir / "audio.json", {}).get("loudness") or []
    return float(max(loud)) if loud else None


def funny_names(titles: list[str]) -> int:
    """Wie viele Zuschauer die Szene im Namen ihres Clips als lustig kennzeichnen."""
    return sum(1 for t in titles if FUNNY.search(t))


def rate(pdir: Path, duration: float, echoes: int, usual_peak: float | None = None, titles: list[str] | None = None) -> dict:
    """→ {score 0–100, keep, start, end, reasons[]}

    echoes: weitere Clips derselben Szene. usual_peak: üblicher Spitzenpegel des Kanals, denn jeder Streamer ist
    anders ausgesteuert. titles: Namen der Clips dieser Szene.
    """
    loud = _read(pdir / "audio.json", {}).get("loudness") or []
    spoken = segments(pdir)
    events = _read(pdir / "audio_events.json", {})
    words = [w for s in spoken for w in (s.get("words") or [{"start": s["start"], "end": s["end"], "word": s.get("text", "")}])]
    active = active_seconds(loud, words, duration)
    start, end = trim(active, duration)
    inner = active[int(start): int(np.ceil(end))]
    length = max(1.0, end - start)
    gap, quiet = longest_gap(inner), 1 - float(inner.mean())
    ev = {k: count_events(events.get(k) or [], start, end) for k in ("laugh", "scream", "cheer")}
    # Summe der Wahrscheinlichkeiten statt Anzahl: lange, deutliche Lacher zählen mehr als ein unsicherer Treffer
    laughing = float(np.sum(events.get("laugh") or [0.0]))
    named = funny_names(titles or [])
    climax = max(events.get("laugh") or [0.0]) >= CLEAR_LAUGH or named > 0
    lv = np.asarray(loud or [-90.0], dtype=np.float64)
    top, high = float(lv.max()), float(np.percentile(lv, 95))
    talk = min(1.0, len(words) / length / 1.5)
    parts = {"loud": _unit(0.35 + (top - usual_peak) / 9) if usual_peak is not None else 0.35,
             # Lachen ohne Gespräch ist meist nur Hintergrund
             "laugh": min(1.0, _unit(laughing / (4 * length / 30)) * (0.3 + 0.7 * talk) + 0.25 * min(2, named)),
             "burst": _unit((top - high - 1.5) / 5), "talk": talk, "echo": 1 - 0.75 ** echoes}
    score = 100 * sum(WEIGHTS[k] * v for k, v in parts.items()) * (1 - 0.5 * quiet)
    reasons = []
    if echoes:
        reasons.append(f"{echoes} weitere{'r' if echoes == 1 else ''} Clip{'s' if echoes > 1 else ''} derselben Szene")
    reasons += [f"{ev[k]}× {label}" for k, label in (("laugh", "Lachen"), ("scream", "Schreien"), ("cheer", "Jubel")) if ev[k]]
    if named:
        reasons.append("Zuschauer nennen es lustig")
    if parts["loud"] >= 0.7:
        reasons.append("für den Kanal laut")
    if parts["burst"] >= 0.6:
        reasons.append("plötzlicher Ausbruch")
    if gap >= MAX_GAP:
        reasons.append(f"{gap} s Stille")
    funny = parts["laugh"] >= MIN_LAUGH and climax
    good = talk >= MIN_TALK and gap < MAX_GAP and quiet <= MAX_QUIET
    keep = score >= MIN_SCORE and funny and good
    return {"score": round(score, 1), "keep": keep, "start": round(start, 2), "end": round(end, 2), "reasons": reasons,
            "parts": {k: round(v, 2) for k, v in parts.items()}}
