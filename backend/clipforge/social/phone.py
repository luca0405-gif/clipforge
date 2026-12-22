"""Beschreibungstext aufs Handy schicken, sobald ein Clip im TikTok-Postfach liegt.

TikTok übernimmt bei Entwürfen keinen Text (die Schnittstelle kennt nur die Videodatei). Direkt posten mit Text ginge mit
einer ungeprüften App nur, solange das ganze Konto auf privat steht. Darum kommt der fertige Text als Benachrichtigung
über ntfy (binwiederhier/ntfy) mit Kopieren-Knopf; dafür muss das Handy den PC nicht erreichen.

Standardmäßig aus. Übertragen wird nur der Text, der ohnehin öffentlich gepostet werden soll. Mitlesen kann, wer das
zufällig erzeugte Thema kennt.
"""
from __future__ import annotations

import json
import logging
import re
import secrets
import urllib.request

from ..core.config import get_settings
from ..core.errors import ClipError, ErrorCode

log = logging.getLogger("clipforge.phone")

MAX_TAGS = 5  # TikTok erlaubt höchstens 5 Hashtags je Beitrag
MAX_TEXT = 1200  # Der Text steht zweimal in der Nachricht, ntfy nimmt 4096 Byte an

# Twitch-Login → TikTok-Name laut streamscharts.com (niklaswilson: earlygame.com), abgerufen 22.12.2026
HANDLES = {
    "marli": "marliderstreamer",
    "coachlim": "coachlimtwitch",
    "sidneyeweka": "sidneyeweka",
    "niklaswilson": "niklas.wilson",
}


def clean_handle(value: str) -> str:
    """„@name“ oder Profil-Link → name."""
    m = re.search(r"(?:tiktok\.com/)?@?([\w.]{2,24})/?(?:\?.*)?$", value.strip())
    if value.strip() and not m:
        raise ClipError(ErrorCode.INVALID_URL, "Das ist kein TikTok-Name.", "Zum Beispiel @name eintragen.")
    return m.group(1) if m else ""


def post_text(title: str, post: dict, channel: str, handle: str) -> str:
    """Fertige Beschreibung: Titel, Beschreibung, Nennung des Streamers, höchstens fünf Hashtags."""
    head = (post.get("title") or title).strip()
    # Die lokale Beschreibung wiederholt meist den Titel und nennt den Kanal, beides steht hier schon
    desc = "" if post.get("source") == "lokal" else (post.get("description") or "").strip()
    credit = f"🎥 @{handle}" if handle else f"🎥 twitch.tv/{channel}" if channel else ""
    tags = list(dict.fromkeys(t.lower() for t in [re.sub(r"\W", "", channel), *post.get("hashtags", [])]
                              if t and t.lower() != "shorts"))[:MAX_TAGS]
    body = "\n\n".join(x for x in (head, desc) if x)
    tail = "\n\n".join(x for x in (credit, " ".join(f"#{t}" for t in tags)) if x)
    room = MAX_TEXT - len(tail.encode()) - 8
    if len(body.encode()) > room:
        body = body.encode()[:room].decode(errors="ignore").rsplit(" ", 1)[0] + " …"
    return "\n\n".join(x for x in (body, tail) if x)


def enabled() -> bool:
    return bool(get_settings().phone_topic)


def info() -> dict:
    s = get_settings()
    if not s.phone_topic:
        return {"enabled": False, "topic": "", "server": s.phone_server, "link": "", "qr": ""}
    import segno

    server = s.phone_server.rstrip("/")
    host = server.split("://", 1)[-1]
    # ntfy://-Links öffnen die Android-App und abonnieren das Thema
    link = f"ntfy://{host}/{s.phone_topic}?display=ClipForge" + ("&secure=false" if server.startswith("http://") else "")
    return {"enabled": True, "topic": s.phone_topic, "server": server, "link": link,
            "qr": segno.make(link, micro=False).svg_data_uri(scale=4, border=4, light="#ffffff")}


def switch(on: bool) -> dict:
    s = get_settings()
    s.apply({"phone_topic": (s.phone_topic or f"clipforge-{secrets.token_urlsafe(18)}") if on else ""})
    return info()


def _publish(payload: dict) -> None:
    s = get_settings()
    req = urllib.request.Request(s.phone_server.rstrip("/") + "/", method="POST",
                                 data=json.dumps({"topic": s.phone_topic, **payload}, ensure_ascii=False).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15):
            pass
    except OSError as e:
        raise ClipError(ErrorCode.NETWORK_ERROR, "Der Text kam nicht aufs Handy.",
                        "Über „Handy“ in der Entwurfsliste noch einmal senden.", detail=str(e)) from e


def send_text(title: str, text: str) -> None:
    if not enabled():
        raise ClipError(ErrorCode.CONFLICT, "Die Handy-Benachrichtigung ist noch aus.", "Zuerst einschalten.")
    _publish({"title": title, "message": text, "tags": ["clapper"], "actions": [
        {"action": "copy", "label": "Text kopieren", "value": text},
        {"action": "view", "label": "TikTok öffnen", "url": "https://www.tiktok.com/"}]})
