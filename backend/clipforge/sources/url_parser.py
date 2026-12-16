"""Erkennt YouTube- und Twitch-Links und normalisiert sie."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from ..core.errors import ClipError, ErrorCode


@dataclass(frozen=True)
class SourceRef:
    platform: str  # youtube | twitch | local
    kind: str  # video | live | vod | clip | channel | file
    id: str
    url: str
    start_hint: float | None = None  # ?t=… aus der URL


_YT_ID = r"[A-Za-z0-9_-]{11}"
_TIME = re.compile(r"^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s?)?$")


def _parse_time(v: str | None) -> float | None:
    if not v:
        return None
    if v.isdigit():
        return float(v)
    m = _TIME.match(v)
    if not m or not any(m.groups()):
        return None
    h, mi, s = (int(x) if x else 0 for x in m.groups())
    return float(h * 3600 + mi * 60 + s)


def parse_source(raw: str) -> SourceRef:
    text = (raw or "").strip()
    if not text:
        raise ClipError(ErrorCode.INVALID_URL, "Bitte einen Link eingeben.")

    # Lokale Datei (Pfad oder file://)
    if text.startswith("file://") or re.match(r"^[A-Za-z]:[\\/]", text) or text.startswith("/"):
        p = Path(text.removeprefix("file://"))
        if not p.is_file():
            raise ClipError(ErrorCode.INVALID_URL, f"Datei nicht gefunden: {p}")
        return SourceRef("local", "file", p.stem, str(p.resolve()))

    if not re.match(r"^https?://", text, re.IGNORECASE):
        text = "https://" + text
    u = urlparse(text)
    host = (u.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    q = parse_qs(u.query)
    path = u.path.rstrip("/")

    if host in ("youtube.com", "music.youtube.com", "youtube-nocookie.com", "youtu.be"):
        t = _parse_time((q.get("t") or q.get("start") or [None])[0])
        if host == "youtu.be":
            vid = path.lstrip("/")
            if re.fullmatch(_YT_ID, vid):
                return SourceRef("youtube", "video", vid, f"https://www.youtube.com/watch?v={vid}", t)
        if "v" in q and re.fullmatch(_YT_ID, q["v"][0]):
            vid = q["v"][0]
            return SourceRef("youtube", "video", vid, f"https://www.youtube.com/watch?v={vid}", t)
        m = re.fullmatch(rf"/(?:shorts|live|embed|v)/({_YT_ID})", path)
        if m:
            kind = "live" if path.startswith("/live") else "video"
            return SourceRef("youtube", kind, m.group(1), f"https://www.youtube.com/watch?v={m.group(1)}", t)
        m = re.fullmatch(r"/(@[\w.-]+|channel/[\w-]+|c/[\w-]+)/live", path)
        if m:
            return SourceRef("youtube", "live", m.group(1), f"https://www.youtube.com/{m.group(1)}/live")
        if "list" in q:
            raise ClipError(ErrorCode.UNSUPPORTED_SITE, "Playlists werden nicht unterstützt.",
                            "Bitte den Link eines einzelnen Videos verwenden.")
        raise ClipError(ErrorCode.INVALID_URL, "Kein gültiger YouTube-Videolink.",
                        "Beispiel: https://www.youtube.com/watch?v=dQw4w9WgXcQ")

    if host in ("twitch.tv", "clips.twitch.tv"):
        t = _parse_time((q.get("t") or [None])[0])
        if host == "clips.twitch.tv" and path:
            slug = path.lstrip("/")
            return SourceRef("twitch", "clip", slug, f"https://clips.twitch.tv/{slug}")
        m = re.fullmatch(r"/videos/(\d+)", path)
        if m:
            return SourceRef("twitch", "vod", m.group(1), f"https://www.twitch.tv/videos/{m.group(1)}", t)
        m = re.fullmatch(r"/[\w]+/clip/([\w-]+)", path)
        if m:
            return SourceRef("twitch", "clip", m.group(1), f"https://clips.twitch.tv/{m.group(1)}")
        m = re.fullmatch(r"/([A-Za-z0-9_]{3,25})", path)
        if m and m.group(1).lower() not in ("directory", "videos", "settings", "search", "downloads", "p"):
            return SourceRef("twitch", "live", m.group(1).lower(), f"https://www.twitch.tv/{m.group(1).lower()}")
        raise ClipError(ErrorCode.INVALID_URL, "Kein gültiger Twitch-Link.",
                        "Unterstützt: twitch.tv/videos/<id>, twitch.tv/<kanal> (live), Clip-Links.")

    raise ClipError(ErrorCode.UNSUPPORTED_SITE, f"„{host or text}“ wird nicht unterstützt.",
                    "Unterstützt werden YouTube- und Twitch-Links sowie lokale Videodateien.")
