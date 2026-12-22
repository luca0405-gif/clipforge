"""Überschrift aus 2 bis 3 Wörtern, die im Video über dem Bild steht.

Mit Claude aus dem Transkript. Ohne Zugang aus den Namen, die Zuschauer den Clips derselben Szene gegeben haben, sonst
aus dem auffälligsten Wort im Gesagten. Das ist nur ein Vorschlag, in den Einstellungen des Clips änderbar.
"""
from __future__ import annotations

import json
import logging
import re
from collections import Counter

from ..analysis.vocab import CHANNELS
from ..core.config import get_settings
from .metadata import CLAUDE_MODEL, STOP, claude_available

log = logging.getLogger("clipforge.headline")
MAX_WORDS = 3
_WORD = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*|\d+")
# Füllwörter und Einträge, die nichts beschreiben
EMPTY = {"clip", "clips", "marli", "lol", "lul", "gg", "xd", "test", "neu", "teil", "part", "twitch", "stream", "live",
         "hallo", "danke", "digga", "bruder", "alter", "junge", "mann", "chat", "ding", "sache", "mal", "bitte", "krass",
         "prime", "sub", "subs", "abo", "follower", "leute", "ahnung", "moment", "gott", "okay", "youtube"}


def _is_word(w: str) -> bool:
    """Echtes Wort statt Tastensalat wie „denjsndsdnjsn“, „zzz“ oder „21321“."""
    low = w.lower()
    if w.isdigit():
        return len(w) <= 3
    return bool(re.search(r"[aeiouyäöü]", low)) and not re.search(r"(.)\1\1", low) and not re.search(
        r"[bcdfghjklmnpqrstvwxz]{6,}", low) and len(set(low)) > 1


def from_titles(titles: list[str], channel: str = "") -> str:
    """Bester kurzer Name unter den Clips derselben Szene; Namen, deren Wörter mehrfach vorkommen, zuerst."""
    texts = []
    for t in titles:
        t = re.split(r"\s[|•]\s|\s[-–]\s*!", t)[0]
        words = [w for w in _WORD.findall(re.sub(r"(?<!\S)!\w+", "", t)) if _is_word(w)]
        if words and len(words) == len(_WORD.findall(re.sub(r"(?<!\S)!\w+", "", t))):
            texts.append(words)
    common = Counter(w.lower() for ws in texts for w in {x.lower(): x for x in ws}.values())
    best, best_points = "", 0.0
    for ws in texts:
        telling = [w for w in ws if w.lower() not in STOP | EMPTY and len(w) > 2 and w.lower() != channel.lower()]
        if not telling or not 2 <= len(ws) <= 4:
            continue
        points = 2 * (len(ws) <= MAX_WORDS) + len(telling) + 0.5 * sum(common[w.lower()] - 1 for w in telling)
        if points > best_points:
            best, best_points = " ".join(ws), points
    return best


def from_speech(segments: list[dict], channel: str, start: float, end: float) -> str:
    """Name des Streamers und das auffälligste Hauptwort (im Deutschen großgeschrieben, nicht am Satzanfang)."""
    found: Counter[str] = Counter()
    names = {w.lower() for ws in CHANNELS.values() for w in ws}
    for s in segments:
        if s["end"] < start or s["start"] > end:
            continue
        for sentence in re.split(r"[.!?…]+\s*", s.get("text", "")):
            for w in _WORD.findall(sentence)[1:]:
                if w[0].isupper() and not w.isupper() and len(w) >= 5 and w.lower() not in STOP | EMPTY | names and _is_word(w):
                    found[w] += 1
    if not found:
        return ""
    # Mehrfach gesagt vor lang: lange Wörter sind meist die konkreteren
    noun = max(found, key=lambda w: (found[w], len(w)))
    who = {"coachlim": "CoachLim", "sidneyeweka": "Sidney", "eliasn97": "Eli", "niklaswilson": "Willy"}.get(
        channel.lower(), channel[:1].upper() + channel[1:])
    return f"{who}: {noun}" if who else noun


def _claude(text: str, titles: list[str], channel: str) -> str:
    import anthropic

    client = anthropic.Anthropic(api_key=get_settings().anthropic_api_key or None, max_retries=2, timeout=60)
    resp = client.messages.create(
        model=CLAUDE_MODEL, max_tokens=1000,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": {
            "type": "object", "additionalProperties": False, "required": ["headline"],
            "properties": {"headline": {"type": "string"}}}}},
        messages=[{"role": "user", "content": (
            "Schreibe eine Überschrift aus 2 bis 3 deutschen Wörtern, die im Video über dem Bild steht. Sie beschreibt, was "
            "im Clip passiert, macht neugierig und erfindet nichts. Ohne Emojis, Hashtags und Satzzeichen am Ende.\n\n"
            f"Streamer: {channel}\nNamen der Zuschauer für diese Szene: {', '.join(titles[:15]) or '–'}\n\n"
            f"Transkript:\n{text[:6000] or '(keins)'}")}])
    if resp.stop_reason == "refusal":
        return ""
    raw = json.loads(next(b.text for b in resp.content if b.type == "text"))["headline"]
    return " ".join(raw.split()[:4])


def suggest(titles: list[str], segments: list[dict], channel: str, start: float, end: float) -> str:
    if claude_available():
        text = " ".join(s.get("text", "") for s in segments if s["end"] >= start and s["start"] <= end)
        try:
            if found := _claude(text, titles, channel):
                return found[:40]
        except Exception as e:  # noqa: BLE001 – Netz, Auth, Limit: lokaler Vorschlag
            log.warning("Überschrift mit Claude fehlgeschlagen: %s", e)
    return (from_titles(titles, channel) or from_speech(segments, channel, start, end))[:40]
