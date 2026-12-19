"""Fusion der Signale zu Highlight-Vorschlägen mit sauberen Clip-Grenzen."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .signals import smooth

DEFAULT_WEIGHTS = {"heatmap": 1.0, "chat": 1.2, "loudness": 0.8, "transcript": 0.7, "reaction": 0.8}
LABELS = {"heatmap": "Meistgesehen", "chat": "Chat-Spike", "loudness": "Lautstärke-Peak",
          "transcript": "Erregte Sprache", "reaction": "Lachen/Schreie/Jubel"}


@dataclass
class Highlight:
    start: float
    end: float
    peak: float
    score: float
    reasons: list[str] = field(default_factory=list)
    title: str = ""


def combine(signals: dict[str, np.ndarray], weights: dict[str, float] | None = None) -> np.ndarray:
    w = {**DEFAULT_WEIGHTS, **(weights or {})}
    active = {k: v for k, v in signals.items() if v.size and np.any(v)}
    if not active:
        return np.zeros(max((v.size for v in signals.values()), default=0), dtype=np.float32)
    n = max(v.size for v in active.values())
    total = np.zeros(n, dtype=np.float32)
    wsum = 0.0
    for k, v in active.items():
        total[: v.size] += w.get(k, 1.0) * v
        wsum += w.get(k, 1.0)
    return smooth(total / wsum, 5)


def _snap(t: float, candidates: list[float], tol: float) -> float:
    best, dist = t, tol
    for c in candidates:
        d = abs(c - t)
        if d < dist:
            best, dist = c, d
    return best


def find_highlights(signals: dict[str, np.ndarray], duration: float, *, target_len: float = 30.0,
                    min_len: float = 12.0, max_len: float = 75.0, count: int = 10,
                    weights: dict[str, float] | None = None, sentence_starts: list[float] | None = None,
                    sentence_ends: list[float] | None = None, scene_cuts: list[float] | None = None,
                    segments: list[dict] | None = None) -> tuple[list[Highlight], np.ndarray]:
    score = combine(signals, weights)
    n = score.size
    if n == 0:
        return [], score
    taken = np.zeros(n, dtype=bool)
    order = np.argsort(-score)
    results: list[Highlight] = []
    starts = sorted((sentence_starts or []) + (scene_cuts or []))
    ends = sorted((sentence_ends or []) + (scene_cuts or []))
    thresh = max(0.15, float(np.percentile(score, 75)))
    for idx in order:
        if len(results) >= count or score[idx] < thresh:
            break
        if taken[idx]:
            continue
        # Fenster: der Höhepunkt liegt im letzten Drittel (Aufbau + Payoff)
        s = idx - target_len * 0.65
        e = idx + target_len * 0.35
        # Erweitern, solange das Signal hoch bleibt
        while e - s < max_len and int(e) < n - 1 and score[int(e)] > score[idx] * 0.6:
            e += 1
        s = max(0.0, _snap(s, starts, 4.0))
        e = min(duration, _snap(e, ends, 4.0))
        if e - s < min_len:
            e = min(duration, s + min_len)
        if e - s > max_len:
            s = e - max_len
        si, ei = int(s), int(min(n, np.ceil(e)))
        if taken[si:ei].mean() > 0.3:
            continue
        taken[max(0, si - 5): min(n, ei + 5)] = True
        reasons = []
        for k, v in signals.items():
            if v.size > idx and v[max(0, si):ei].size and v[max(0, si):ei].max() > 0.6:
                reasons.append(LABELS.get(k, k))
        title = ""
        if segments:
            inside = [sg["text"] for sg in segments if sg["start"] >= s - 1 and sg["end"] <= e + 1]
            title = (max(inside, key=len) if inside else "")[:80]
        results.append(Highlight(round(s, 2), round(e, 2), float(idx), round(float(score[idx]), 3), reasons, title))
    results.sort(key=lambda h: h.start)
    return results, score
