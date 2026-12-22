"""Neueste Twitch-Clips eines Kanals finden (anonym über yt-dlp, kein API-Schlüssel nötig).

Twitch liefert Clips nur nach Aufrufen sortiert. Deshalb wird die ganze Liste des Zeitraums gelesen und hier nach
Erstellungszeit sortiert, damit auch Clips mit wenigen Aufrufen vorne landen.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import islice

from ..core.errors import ClipError
from ..sources.url_parser import parse_source

DAY = timedelta(days=1)
MAX_CLIPS = 1000  # pro Abruf
MIN_SECONDS = 5.0
SAME_MOMENT = timedelta(minutes=3)  # Zuschauer clippen dieselbe Szene oft mehrfach kurz hintereinander
SEEN_LIMIT = 300


@dataclass(frozen=True)
class FeedClip:
    slug: str
    url: str
    title: str
    created: datetime
    duration: float
    views: int


def _fetch(channel: str, span: str) -> list[FeedClip]:
    import yt_dlp
    from yt_dlp.utils import DownloadError, ExtractorError

    from ..sources.ytdlp import base_opts, map_error

    out = []
    try:
        with yt_dlp.YoutubeDL({**base_opts(), "skip_download": True}) as ydl:
            info = ydl.extract_info(f"https://www.twitch.tv/{channel}/clips?filter=clips&range={span}",
                                    download=False, process=False) or {}
            for e in islice(info.get("entries") or [], MAX_CLIPS):
                if not e.get("timestamp") or not e.get("url"):
                    continue
                try:
                    ref = parse_source(e["url"])
                except ClipError:
                    continue
                if ref.kind == "clip":
                    out.append(FeedClip(ref.id, ref.url, e.get("title") or "", datetime.fromtimestamp(e["timestamp"], UTC),
                                        float(e.get("duration") or 0), int(e.get("view_count") or 0)))
    except (DownloadError, ExtractorError) as e:
        raise map_error(e) from e
    return out


def newest_clips(channel: str) -> list[FeedClip]:
    """Clips der letzten 24 Stunden, neueste zuerst. Gibt es keine, bleibt die Liste leer; ältere rücken nicht nach."""
    oldest = datetime.now(UTC) - DAY
    clips = [c for c in _fetch(channel, "24hr") if c.created >= oldest]
    return sorted(clips, key=lambda c: c.created, reverse=True)


def pick(clips: list[FeedClip], seen: list[dict], n: int) -> list[FeedClip]:
    """Die n neuesten Clips, die nach dem zuletzt geholten entstanden sind und nicht dieselbe Szene zeigen."""
    slugs = {x["slug"] for x in seen}
    times = [datetime.fromisoformat(x["created"]) for x in seen]
    last = max(times, default=None)
    out: list[FeedClip] = []
    for c in clips:
        if len(out) >= n:
            break
        if last and c.created <= last:
            continue
        if c.slug in slugs or c.duration < MIN_SECONDS or any(abs(c.created - t) < SAME_MOMENT for t in times):
            continue
        out.append(c)
        times.append(c.created)
    return out
