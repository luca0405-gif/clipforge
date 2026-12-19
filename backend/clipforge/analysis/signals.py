"""Wandelt Rohdaten (Lautheit, Chat, Heatmap, Transkript) in normierte Sekunden-Signale um."""
from __future__ import annotations

import re

import numpy as np

HYPE_WORDS = re.compile(
    r"\b(oh mein gott|krass|alter|was zur|wtf|omg|no way|let'?s go|digga|unglaublich|hahaha+|lol|insane|"
    r"what the|holy|oh no|nein nein|ja+ ?ja+|geil|wahnsinn|clip (it|that)|clip das|"
    # Englisch
    r"oh wow|wo+w|oh my (god|gosh|goodness|lord)|amazing|incredible|unbelievable|awesome|crazy|"
    r"oh (shit|snap|boy)|are you (kidding|serious)|you'?re kidding|what is (this|that|happening)|"
    # Deutsch
    r"ach du (scheiße|meine güte)|wie geil|ist das (krank|krass)|nicht dein ernst|boah+|oha+|heftig|"
    r"brutal|ohne witz)\b", re.IGNORECASE)
HYPE_EMOTES = re.compile(r"\b(LUL|LULW|KEKW|OMEGALUL|Pog|PogChamp|PogU|POGGERS|monkaS|monkaW|Kappa|"
                         r"EZ|catJAM|W+|L+|\?\?\?+|xD+|lmao|lol)\b")


def _norm(x: np.ndarray) -> np.ndarray:
    """Robuste Normierung auf 0..1 (Median → 0, 98. Perzentil → 1)."""
    if x.size == 0 or not np.any(x):
        return np.zeros_like(x, dtype=np.float32)
    lo, hi = np.median(x), np.percentile(x, 98)
    if hi - lo < 1e-6:
        return np.zeros_like(x, dtype=np.float32)
    return np.clip((x - lo) / (hi - lo), 0, 1).astype(np.float32)


def smooth(x: np.ndarray, win: int) -> np.ndarray:
    """Gleitender Mittelwert, Ausgabe immer so lang wie die Eingabe.

    np.convolve(mode="same") liefert max(len(x), win) Werte – bei Clips, die kürzer als das Fenster sind
    (Twitch-Clips < 1 min gegen das 61-s-Fenster), passten die Längen sonst nicht mehr zusammen.
    """
    win = min(int(win), x.size)
    if win <= 1 or x.size == 0:
        return x
    k = np.ones(win, dtype=np.float32) / win
    return np.convolve(x, k, mode="same")[: x.size]


def loudness_signal(loudness: list[float], n: int) -> np.ndarray:
    """Plötzliche Lautheit gegenüber dem lokalen Grundpegel (Jubel, Schreie, Lachen)."""
    a = np.full(n, -60.0, dtype=np.float32)
    lv = np.asarray(loudness[:n], dtype=np.float32)
    a[: lv.size] = lv
    a = np.maximum(a, -60)
    # Grundpegel: gleitender Median über 60 s (über Perzentil-Approximation per Faltung)
    base = smooth(a, 61)
    excess = np.maximum(0, a - base)
    return _norm(smooth(excess, 3) + 0.25 * _norm(a))


def chat_signal(msgs: list[dict], n: int, delay: float = 6.0) -> np.ndarray:
    """Chat-Aktivität pro Sekunde, Emotes stärker gewichtet, um die typische Reaktionsverzögerung verschoben."""
    a = np.zeros(n, dtype=np.float32)
    for m in msgs:
        i = int(m["t"] - delay)
        if 0 <= i < n:
            w = 1.0 + 0.5 * min(m.get("emotes", 0), 4)
            if HYPE_EMOTES.search(m.get("text", "")):
                w += 1.0
            a[i] += w
    rate = smooth(a, 10)
    base = smooth(rate, 301)
    return _norm(np.maximum(0, rate - base))


def reaction_signal(events: dict[str, list[float]], n: int) -> np.ndarray:
    """Lachen, Schreie und Jubel aus dem Ton. Wahrscheinlichkeiten ab 0,6 zählen voll."""
    a = np.zeros(n, dtype=np.float32)
    for values in events.values():
        v = np.asarray(values[:n], dtype=np.float32)
        a[: v.size] = np.maximum(a[: v.size], v)
    return np.clip(a / 0.6, 0, 1)


def heatmap_signal(heatmap: list[dict], n: int) -> np.ndarray:
    a = np.zeros(n, dtype=np.float32)
    for h in heatmap:
        s, e = int(h["start"]), int(np.ceil(h["end"]))
        a[max(0, s): min(n, e)] = max(0.0, float(h["value"]))
    return _norm(a)


def transcript_signal(segments: list[dict], n: int) -> np.ndarray:
    """Erregte Sprache: Hype-Wörter, Ausrufe, schnelles Sprechtempo."""
    a = np.zeros(n, dtype=np.float32)
    for seg in segments:
        s, e = int(seg["start"]), int(np.ceil(seg["end"]))
        if e <= s or s >= n:
            continue
        text = seg.get("text", "")
        words = len(text.split())
        rate = words / max(0.5, seg["end"] - seg["start"])
        score = 0.15 * min(rate / 4.0, 1.5)
        score += 0.6 * len(HYPE_WORDS.findall(text))
        score += 0.2 * text.count("!") + 0.1 * text.count("?")
        a[s: min(n, e)] += score
    return _norm(smooth(a, 5))
