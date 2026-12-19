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

from .audio_events import count_events
from .signals import HYPE_WORDS, loudness_signal

WEIGHTS = {"audience": 0.22, "hook": 0.21, "intensity": 0.16, "emotion": 0.08, "peak": 0.09, "payoff": 0.09,
           "length": 0.09, "speech": 0.06}
# Name des Faktors in der Begründung
FACTORS = {"audience": "Chat-Hype / Zuschauer", "hook": "Hook (erste 3 s)", "intensity": "Intensität",
           "emotion": "Emotion / Lacher", "peak": "Höhepunkt", "payoff": "Payoff", "length": "Länge",
           "speech": "Tempo"}
LABELS = {"audience": "Chat-Hype", "hook": "Starker Einstieg", "intensity": "Durchgehend intensiv",
          "emotion": "Viel Emotion", "peak": "Großer Höhepunkt", "payoff": "Klarer Payoff", "length": "Ideale Länge",
          "speech": "Hohes Tempo"}
WEAK = {"audience": "Wenig Zuschauer-Reaktion", "hook": "Schwacher Einstieg", "intensity": "Wenig Intensität",
        "emotion": "Wenig Emotion", "peak": "Kein klarer Höhepunkt", "payoff": "Payoff fehlt",
        "length": "Ungünstige Länge", "speech": "Wenig Sprache"}
# Warum ein Signal fehlen kann (dann wird sein Gewicht auf die übrigen Faktoren verteilt)
MISSING = {"audience": "Kein Chat und keine „Meistgesehen“-Kurve verfügbar",
           "emotion": "Kein Transkript – Lacher und Ausrufe nicht erkennbar",
           "speech": "Kein Transkript", "hook": "Keine Analyse", "intensity": "Keine Analyse",
           "peak": "Keine Analyse", "payoff": "Keine Analyse"}
LAUGH = re.compile(r"\b(ha(ha)+|hehe+|lol|lmao|xd+|kek\w*|lul\w*)\b|[(\[]\s*(lacht|lachen|gelächter|laughs?|"
                   r"laughter)\s*[)\]]|😂|🤣", re.IGNORECASE)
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
               segments: list[dict] | None, weights: dict[str, float] | None = None,
               events: dict[str, list[float]] | None = None) -> dict:
    """Bewertet einen Bereich. curve = kombinierter Highlight-Score pro Sekunde (0..1)."""
    d = max(0.1, end - start)
    n = curve.size
    si, ei = int(max(0, start)), int(min(n, np.ceil(end)))
    parts: dict[str, float] = {"length": _length_fit(d)}
    details: dict[str, str] = {"length": f"{d:.0f} s lang (ideal 15–40 s)"}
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
        rel = float(np.argmax(seg)) / max(1, seg.size - 1)
        parts["payoff"] = _payoff(rel) * prominence
        details["intensity"] = f"Stärkste 30 % des Clips bei {parts['intensity']:.0%} des Projekt-Spitzenwerts"
        details["peak"] = f"Höhepunkt nach {int(np.argmax(seg))} s mit {parts['peak']:.0%} des Projekt-Spitzenwerts"
        details["hook"] = f"Erste {HOOK_SECONDS:.0f} s erreichen {hook.max() / ref:.0%} des Spitzenwerts"
        details["payoff"] = (f"Höhepunkt bei {rel:.0%} der Cliplänge"
                             + (" – gut: Aufbau davor, Auflösung danach" if 0.35 <= rel <= 0.9 else
                                " – zu früh, danach fällt der Clip ab" if rel < 0.35 else " – Clip endet im Höhepunkt")
                             + ("" if prominence >= 0.6 else ", Ausschlag aber schwach"))
    if audience is not None and audience.size and np.any(audience):
        a = audience[si:min(audience.size, ei)]
        if a.size:
            parts["audience"] = float(np.clip(0.6 * a.max() + 0.4 * np.sort(a)[-max(1, a.size // 3):].mean(), 0, 1))
            details["audience"] = f"Chat/„Meistgesehen“ erreicht {a.max():.0%} des Projekt-Höchstwerts"
    # Reaktionen aus dem Ton: Lachen zählt doppelt, Schreie und Jubel einfach
    ev = {k: count_events(v, start, end) for k, v in (events or {}).items()}
    ev_hits = 2 * ev.get("laugh", 0) + ev.get("scream", 0) + ev.get("cheer", 0)
    ev_text = [f"{ev[k]}× {t} im Ton" for k, t in (("laugh", "Lachen"), ("scream", "Schreien"), ("cheer", "Jubel"))
               if ev.get(k)]
    if ev_hits:
        parts["emotion"] = float(np.clip(ev_hits / (4 * d / 30), 0, 1))
        details["emotion"] = ", ".join(ev_text)
    if segments:
        words = _words_in(segments, start, end)
        if words:
            wps = len(words) / d
            parts["speech"] = float(np.clip(wps / 2.2, 0, 1))
            details["speech"] = f"{wps:.1f} Wörter pro Sekunde (ab 2,2 voll)"
            text = " ".join(w["word"] for w in words)
            laughs = len(LAUGH.findall(text))
            hype = len(HYPE_WORDS.findall(text))
            shouts = text.count("!")
            # Lacher zählen doppelt; ~4 Ereignisse pro 30 s = volle Punktzahl
            # Dieselbe Reaktion steht oft in Text UND Ton → nicht doppelt zählen
            hits = 2 * max(laughs, ev.get("laugh", 0)) + hype + max(0.5 * shouts, ev.get("scream", 0)) + ev.get("cheer", 0)
            parts["emotion"] = float(np.clip(hits / (4 * d / 30), 0, 1))
            found = [f"{laughs}× Lachen" if laughs else "", f"{hype}× Hype-Wort" if hype else "",
                     f"{shouts}× Ausruf" if shouts else "", *ev_text]
            details["emotion"] = ", ".join(x for x in found if x) or "Keine Lacher, Ausrufe oder Hype-Wörter"
            first = " ".join(w["word"] for w in words if w["start"] <= start + HOOK_SECONDS)
            if first and (HYPE_WORDS.search(first) or _QUESTION.search(first)):
                parts["hook"] = min(1.0, parts.get("hook", 0.5) + 0.15)  # gesprochener Hook (Frage/Ausruf)
                details["hook"] = details.get("hook", "Einstieg") + f" + gesprochener Hook „{first[:40]}“"
    return finalize(parts, weights, details)


def finalize(parts: dict[str, float], weights: dict[str, float] | None = None,
             details: dict[str, str] | None = None) -> dict:
    """Komponenten → Score 0–100 mit Stärken/Schwächen und Begründung (auch für Neuberechnung nach Kalibrierung).

    factors: pro Faktor Messwert (0..1), effektives Gewicht, Punkte am Score (Summe = Score), Messdetail und
    Einordnung (treibt/neutral/bremst). Fehlende Signale stehen mit Grund und Gewicht 0 in der Liste.
    """
    weights = weights or current_weights()
    parts = {k: v for k, v in parts.items() if k in weights}
    details = details or {}
    wsum = sum(weights[k] for k in parts)
    total = sum(weights[k] * v for k, v in parts.items()) / wsum if wsum else 0.0
    # Spreizung: mittelmäßige Clips landen im Mittelfeld, nur echte Treffer über 80
    value = round(100 * float(np.clip(total, 0, 1)) ** 1.15, 1)
    strengths = [LABELS[k] for k, v in sorted(parts.items(), key=lambda kv: -kv[1] * weights[kv[0]]) if v >= 0.75][:3]
    weak = [WEAK[k] for k, v in parts.items() if v < 0.4]
    factors = []
    for k, w in weights.items():
        if k in parts:
            eff = w / wsum
            v = parts[k]
            pts = value * (eff * v / total) if total else 0.0
            factors.append({"key": k, "label": FACTORS.get(k, k), "value": round(v, 3), "weight": round(eff, 3),
                            "points": round(pts, 1), "max_points": round(100 * eff, 1), "detail": details.get(k, ""),
                            "effect": "pro" if v >= 0.7 else "con" if v < 0.4 else "neutral"})
        else:
            factors.append({"key": k, "label": FACTORS.get(k, k), "value": None, "weight": 0.0, "points": 0.0,
                            "max_points": 0.0, "detail": MISSING.get(k, "Nicht verfügbar"), "effect": "missing"})
    factors.sort(key=lambda f: (f["effect"] == "missing", -f["points"]))
    pro = [f["label"] for f in factors if f["effect"] == "pro"][:2]
    con = [f["label"] for f in factors if f["effect"] == "con"][:2]
    summary = ("Treiber: " + " und ".join(pro) if pro else "Kein Faktor sticht heraus") + (
        "; bremst: " + " und ".join(con) if con else "") + "."
    return {"score": value, "parts": {k: round(v, 3) for k, v in parts.items()}, "strengths": strengths,
            "weaknesses": weak, "factors": factors, "details": details, "summary": summary}


class ProjectSignals:
    """Lädt die Signale eines Projekts einmal und bewertet beliebig viele Bereiche."""

    def __init__(self, pdir: Path):
        self.curve = np.zeros(0, dtype=np.float32)
        self.audience: np.ndarray | None = None
        self.segments: list[dict] | None = None
        self.events: dict[str, list[float]] | None = None
        evf = pdir / "audio_events.json"
        if evf.exists():
            self.events = json.loads(evf.read_text(encoding="utf-8"))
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
        return score_clip(start, end, self.curve, self.audience, self.segments, events=self.events)


def explain(info: dict | None, score: float | None = None) -> dict:
    """Ältere Bewertungen ohne Begründung nachträglich erklären; Punkte passen zum gespeicherten Score."""
    info = dict(info or {})
    if info.get("factors") or not info.get("parts"):
        return info
    r = finalize(info["parts"], details=info.get("details"))
    target = score if score is not None else info.get("score", r["score"])
    if r["score"] and target != r["score"]:
        f = target / r["score"]
        for x in r["factors"]:
            x["points"] = round(x["points"] * f, 1)
    return {**info, "factors": r["factors"], "summary": r["summary"]}
