"""Viralitäts-Score (0–100) pro Clip für Shorts/TikTok/Reels.

Bewertet, was bei Kurzvideos nachweislich zählt: Zuschauer-Signal (YouTube „Meistgesehen“, Twitch-Chat),
ein starker Einstieg in den ersten Sekunden (Hook), Intensität über den ganzen Clip, ein Höhepunkt mit Auflösung
vor dem Ende (Payoff), eine plattformgerechte Länge und genug Sprache für Untertitel.
Jede Komponente liegt in 0..1; fehlende Signale werden aus der Gewichtung herausgenommen.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np

from .signals import HYPE_WORDS, loudness_signal

WEIGHTS = {"audience": 0.24, "hook": 0.22, "intensity": 0.18, "peak": 0.1, "payoff": 0.1, "length": 0.1,
           "speech": 0.06}
LABELS = {"audience": "Zuschauer-Signal", "hook": "Starker Einstieg", "intensity": "Durchgehend intensiv",
          "peak": "Großer Höhepunkt", "payoff": "Klarer Payoff", "length": "Ideale Länge", "speech": "Viel Sprache"}
WEAK = {"audience": "Wenig Zuschauer-Reaktion", "hook": "Schwacher Einstieg", "intensity": "Wenig Intensität",
        "peak": "Kein klarer Höhepunkt", "payoff": "Payoff fehlt", "length": "Ungünstige Länge", "speech": "Wenig Sprache"}
HOOK_SECONDS = 3.0
_cache: dict = {"mtime": None, "weights": None}


def model_path() -> Path:
    from ..core.config import get_settings

    return get_settings().data_dir / "virality_model.json"


def current_weights() -> dict[str, float]:
    """Kalibrierte Gewichte (Score-Feedback aus echten Aufrufen), sonst die Standardgewichte."""
    p = model_path()
    try:
        mtime = p.stat().st_mtime
    except OSError:
        return WEIGHTS
    if _cache["mtime"] != mtime:
        try:
            w = json.loads(p.read_text(encoding="utf-8")).get("weights") or {}
            _cache["weights"] = {k: float(w.get(k, v)) for k, v in WEIGHTS.items()}
        except (ValueError, OSError):
            _cache["weights"] = WEIGHTS
        _cache["mtime"] = mtime
    return _cache["weights"]
_QUESTION = re.compile(r"[?!]")


def _length_fit(d: float) -> float:
    """15–40 s ideal; darunter zu dünn, darüber sinkt die Durchsehrate."""
    if d < 15:
        return float(np.clip((d - 5) / 10, 0.2, 1.0))
    if d <= 40:
        return 1.0
    return float(np.clip(1.0 - (d - 40) / 80, 0.25, 1.0))


def _payoff(rel_peak: float) -> float:
    """Höhepunkt zwischen 35 % und 90 % des Clips: Aufbau davor, kurze Auflösung danach."""
    if 0.35 <= rel_peak <= 0.9:
        return 1.0
    if rel_peak < 0.35:
        return 0.55 + rel_peak  # Höhepunkt zu früh: Rest des Clips fällt ab
    return float(np.clip(1.0 - (rel_peak - 0.9) * 4, 0.5, 1.0))  # endet abrupt im Höhepunkt


def _words_in(segments: list[dict], a: float, b: float) -> list[dict]:
    out = []
    for sg in segments:
        if sg["end"] < a or sg["start"] > b:
            continue
        for w in sg.get("words") or [{"start": sg["start"], "end": sg["end"], "word": sg.get("text", "")}]:
            if a <= w["start"] <= b:
                out.append(w)
    return out


def score_clip(start: float, end: float, curve: np.ndarray, audience: np.ndarray | None,
               segments: list[dict] | None, weights: dict[str, float] | None = None) -> dict:
    """Bewertet einen Bereich. curve = kombinierter Highlight-Score pro Sekunde (0..1)."""
    d = max(0.1, end - start)
    n = curve.size
    si, ei = int(max(0, start)), int(min(n, np.ceil(end)))
    parts: dict[str, float] = {"length": _length_fit(d)}
    if n and ei > si:
        seg = curve[si:ei]
        ref = float(np.percentile(curve, 97)) or float(curve.max()) or 1.0
        top = np.sort(seg)[-max(1, int(seg.size * 0.3)):]
        parts["intensity"] = float(np.clip(top.mean() / ref, 0, 1))
        parts["peak"] = float(np.clip(seg.max() / ref, 0, 1))
        hook = seg[: max(1, int(HOOK_SECONDS))]
        # Einstieg zählt relativ zum Projekt UND relativ zum eigenen Höhepunkt
        own = min(1.0, float(seg.max()) / ref)  # relative Werte zählen nur, wenn der Clip überhaupt Ausschläge hat
        parts["hook"] = float(np.clip(0.6 * hook.max() / ref + 0.4 * own * hook.max() / max(seg.max(), 1e-6), 0, 1))
        prominence = float(np.clip((seg.max() - np.median(seg)) / (0.3 * ref), 0, 1))
        parts["payoff"] = _payoff(float(np.argmax(seg)) / max(1, seg.size - 1)) * prominence
    if audience is not None and audience.size and np.any(audience):
        a = audience[si:min(audience.size, ei)]
        if a.size:
            parts["audience"] = float(np.clip(0.6 * a.max() + 0.4 * np.sort(a)[-max(1, a.size // 3):].mean(), 0, 1))
    if segments:
        words = _words_in(segments, start, end)
        if words:
            wps = len(words) / d
            parts["speech"] = float(np.clip(wps / 2.2, 0, 1))
            first = " ".join(w["word"] for w in words if w["start"] <= start + HOOK_SECONDS)
            if first and (HYPE_WORDS.search(first) or _QUESTION.search(first)):
                parts["hook"] = min(1.0, parts.get("hook", 0.5) + 0.15)  # gesprochener Hook (Frage/Ausruf)
    return finalize(parts, weights)


def finalize(parts: dict[str, float], weights: dict[str, float] | None = None) -> dict:
    """Komponenten → Score 0–100 mit Stärken/Schwächen (auch für Neuberechnung nach Kalibrierung)."""
    weights = weights or current_weights()
    wsum = sum(weights[k] for k in parts)
    total = sum(weights[k] * v for k, v in parts.items()) / wsum if wsum else 0.0
    # Spreizung: mittelmäßige Clips landen im Mittelfeld, nur echte Treffer über 80
    value = round(100 * float(np.clip(total, 0, 1)) ** 1.15, 1)
    strengths = [LABELS[k] for k, v in sorted(parts.items(), key=lambda kv: -kv[1] * weights[kv[0]]) if v >= 0.75][:3]
    weak = [WEAK[k] for k, v in parts.items() if v < 0.4]
    return {"score": value, "parts": {k: round(v, 3) for k, v in parts.items()}, "strengths": strengths,
            "weaknesses": weak}


class ProjectSignals:
    """Lädt die Signale eines Projekts einmal und bewertet beliebig viele Bereiche."""

    def __init__(self, pdir: Path):
        self.curve = np.zeros(0, dtype=np.float32)
        self.audience: np.ndarray | None = None
        self.segments: list[dict] | None = None
        an, au, tr = pdir / "analysis.json", pdir / "audio.json", pdir / "transcript.json"
        if an.exists():
            data = json.loads(an.read_text(encoding="utf-8"))
            self.curve = np.asarray(data.get("score") or [], dtype=np.float32)
            sigs = data.get("signals") or {}
            aud = [np.asarray(sigs[k], dtype=np.float32) for k in ("heatmap", "chat") if sigs.get(k)]
            if aud:
                m = max(a.size for a in aud)
                self.audience = np.max([np.pad(a, (0, m - a.size)) for a in aud], axis=0)
        elif au.exists():
            loud = json.loads(au.read_text(encoding="utf-8")).get("loudness") or []
            self.curve = loudness_signal(loud, len(loud))
        if tr.exists():
            self.segments = json.loads(tr.read_text(encoding="utf-8")).get("segments")

    def score(self, start: float, end: float) -> dict:
        return score_clip(start, end, self.curve, self.audience, self.segments)
