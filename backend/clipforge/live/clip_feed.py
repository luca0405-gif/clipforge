"""Neueste Twitch-Clips eines Kanals finden (anonym über yt-dlp, kein API-Schlüssel nötig).

Twitch liefert Clips nur nach Aufrufen sortiert. Deshalb wird die ganze Liste des Zeitraums gelesen und hier nach
Erstellungszeit sortiert, damit auch Clips mit wenigen Aufrufen vorne landen.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import islice

from ..analysis.clip_quality import funny_names
from ..core.errors import ClipError
from ..sources.url_parser import parse_source

DAY = timedelta(days=1)
MAX_CLIPS = 1000  # pro Abruf
MIN_SECONDS = 5.0
SAME_MOMENT = timedelta(minutes=3)  # Zuschauer clippen dieselbe Szene oft mehrfach kurz hintereinander
SETTLED = timedelta(minutes=5)
MIN_ECHOES, MAX_ECHOES = 2, 4  # so viele weitere Clips muss eine Szene mindestens haben
IDEAL_SECONDS = 30.0
FEW_CLIPS = 20  # so kurze Listen werden ganz geprüft, dort clippt kaum jemand dieselbe Szene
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


def echoes(clip: FeedClip, clips: list[FeedClip]) -> int:
    """Wie viele weitere Clips Zuschauer von derselben Szene gemacht haben: ein Zeichen, dass dort etwas passiert ist."""
    return sum(1 for c in clips if c.slug != clip.slug and abs(c.created - clip.created) < SAME_MOMENT)


def scene_titles(clip: FeedClip, clips: list[FeedClip]) -> list[str]:
    """Namen aller Clips dieser Szene, der eigene zuerst. Twitch trägt ohne Eingabe den Streamtitel ein; er taucht
    auch an anderen Stellen des Tages auf, beschreibt die Szene nicht und bleibt deshalb weg."""
    scene = [clip, *(c for c in clips if c.slug != clip.slug and abs(c.created - clip.created) < SAME_MOMENT)]
    elsewhere = {c.title.strip().lower() for c in clips if abs(c.created - clip.created) >= 5 * SAME_MOMENT}
    return [c.title for c in scene if c.title.strip().lower() not in elsewhere]


def pick(clips: list[FeedClip], seen: list[dict], n: int, now: datetime | None = None) -> list[tuple[FeedClip, int]]:
    """Bis zu n Clips zum Prüfen: die am häufigsten geclippten Szenen zuerst, bei Gleichstand die neueste.

    Je Szene nur ein Clip. Szenen, die für den Kanal nicht auffallen, bleiben weg; Aufrufe zählen nicht.
    """
    now = now or datetime.now(UTC)
    slugs = {x["slug"] for x in seen}
    times = [datetime.fromisoformat(x["created"]) for x in seen]
    counts = {c.slug: echoes(c, clips) for c in clips}
    # Große Kanäle haben ständig ein paar Clips nebeneinander: dort zählen nur überdurchschnittliche Szenen.
    # Mittelwert je Szene, nicht je Clip, sonst zählen große Szenen mehrfach
    usual = sum(n / (n + 1) for n in counts.values()) / max(1e-9, sum(1 / (n + 1) for n in counts.values()))
    least = min(MAX_ECHOES, max(MIN_ECHOES, round(usual))) if len(clips) > FEW_CLIPS else 0
    # Nennen Zuschauer die Szene lustig, kommt sie früher dran und auch ohne viele weitere Clips in die Prüfung
    rank = {c.slug: counts[c.slug] + 4 * min(2, funny_names(scene_titles(c, clips))) for c in clips}
    ranked = sorted(clips, key=lambda c: (-rank[c.slug], abs(c.duration - IDEAL_SECONDS) > 15, -c.created.timestamp()))
    out: list[tuple[FeedClip, int]] = []
    for c in ranked:
        if len(out) >= n:
            break
        if rank[c.slug] < least or now - c.created < SETTLED:  # die Szene kann gerade noch geclippt werden
            continue
        if c.slug in slugs or c.duration < MIN_SECONDS or any(abs(c.created - t) < SAME_MOMENT for t in times):
            continue
        out.append((c, counts[c.slug]))
        times.append(c.created)
    return out
