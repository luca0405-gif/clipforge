"""Auto-Watch für Twitch-Kanäle.

Prüft angemeldete Kanäle in festem Takt (anonym über streamlink, kein API-Schlüssel nötig). Endet ein Stream, wird das
neue VOD gesucht, als Projekt angelegt, analysiert (Audio, Chat, Transkript) und – falls gewünscht – die viralsten Clips
automatisch exportiert. Twitch braucht nach Streamende oft einige Minuten, bis das VOD erscheint; dann wird erneut
gesucht.
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import UTC, datetime, timedelta

from sqlmodel import select

from ..core.config import get_settings
from ..core.errors import ClipError, ErrorCode
from ..db.models import Project, Watch
from ..db.session import session_scope
from ..jobs.manager import manager

log = logging.getLogger("clipforge.watcher")
CHANNEL_RE = re.compile(r"^[a-z0-9_]{3,25}$")
VOD_WAIT = timedelta(minutes=45)


def normalize_channel(value: str) -> str:
    v = value.strip().lower()
    m = re.search(r"twitch\.tv/([a-z0-9_]+)", v)
    v = m.group(1) if m else v.lstrip("@")
    if not CHANNEL_RE.match(v):
        raise ClipError(ErrorCode.INVALID_URL, f"„{value}“ ist kein gültiger Twitch-Kanal.",
                        "Kanalname oder Link wie https://twitch.tv/kanalname angeben.")
    return v


def check_live(channel: str) -> dict:
    """{'live': bool, 'title': str} – über yt-dlp-Metadaten des Kanals (anonym)."""
    import yt_dlp
    from yt_dlp.utils import DownloadError

    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"https://www.twitch.tv/{channel}", download=False, process=False)
        return {"live": bool(info.get("is_live", True)), "title": info.get("description") or info.get("title") or ""}
    except DownloadError as e:
        msg = str(e).lower()
        if "not currently live" in msg or "is offline" in msg or "does not exist" in msg and "channel" not in msg:
            return {"live": False, "title": ""}
        if "does not exist" in msg:
            raise ClipError(ErrorCode.VIDEO_UNAVAILABLE, f"Twitch-Kanal {channel} existiert nicht.") from e
        raise ClipError(ErrorCode.NETWORK_ERROR, f"Twitch-Status für {channel} nicht abrufbar.", detail=str(e)) from e


def latest_vod(channel: str) -> dict | None:
    """Neuestes Archiv-VOD des Kanals: {'id', 'url', 'title'} oder None."""
    import yt_dlp
    from yt_dlp.utils import DownloadError

    opts = {"quiet": True, "no_warnings": True, "extract_flat": "in_playlist", "playlistend": 1}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"https://www.twitch.tv/{channel}/videos?filter=archives&sort=time",
                                    download=False)
    except DownloadError as e:
        raise ClipError(ErrorCode.NETWORK_ERROR, f"VOD-Liste von {channel} nicht abrufbar.", detail=str(e)) from e
    for entry in info.get("entries") or []:
        vid = str(entry.get("id") or "").lstrip("v")
        if vid:
            return {"id": vid, "url": f"https://www.twitch.tv/videos/{vid}", "title": entry.get("title") or ""}
    return None


def start_vod_pipeline(watch: Watch, vod: dict) -> str:
    """Projekt anlegen und Ingest → Analyse → (Auto-Export) einreihen. Gibt die Projekt-ID zurück."""
    with session_scope() as s:
        existing = s.exec(select(Project).where(Project.url == vod["url"])).first()
        if existing:
            return existing.id
        p = Project(url=vod["url"], platform="twitch", kind="vod", source_id=vod["id"], title=vod.get("title", ""),
                    channel=watch.channel)
        s.add(p)
        s.commit()
        s.refresh(p)
        pid = p.id
    analyze_opts: dict = {"source": "watch", "watch_id": watch.id}
    if watch.auto_export:
        analyze_opts["auto_export"] = {"top_n": watch.top_n, "min_virality": watch.min_virality,
                                       "settings": watch.export_settings or {}}
    manager.submit("ingest", pid, {"auto_analyze": True, "analyze_options": analyze_opts})
    return pid


def _save(wid: str, **fields) -> None:
    with session_scope() as s:
        w = s.get(Watch, wid)
        if w:
            for k, v in fields.items():
                setattr(w, k, v)
            s.add(w)
            s.commit()


def poll_once(watch_id: str) -> None:
    """Ein Prüfschritt für einen Kanal (läuft im Thread)."""
    with session_scope() as s:
        w = s.get(Watch, watch_id)
        if not w or not w.enabled:
            return
        w = Watch.model_validate(w.model_dump())
    now = datetime.now(UTC)
    try:
        if w.status in ("idle", "live", "error"):
            st = check_live(w.channel)
            if st["live"]:
                _save(w.id, status="live", is_live=True, live_title=st["title"], error="", last_checked_at=now,
                      live_started_at=w.live_started_at if w.is_live else now)
                return
            if w.is_live:  # Stream ist gerade zu Ende gegangen
                _save(w.id, status="waiting_vod", is_live=False, last_checked_at=now)
                w.status = "waiting_vod"
            else:
                _save(w.id, status="idle", error="", last_checked_at=now)
                return
        if w.status == "waiting_vod":
            vod = latest_vod(w.channel)
            if vod and vod["id"] != w.last_vod_id:
                pid = start_vod_pipeline(w, vod)
                _save(w.id, status="idle", last_vod_id=vod["id"], last_project_id=pid, last_checked_at=now, error="")
                log.info("Auto-Watch %s: VOD %s → Projekt %s", w.channel, vod["id"], pid)
            elif w.live_started_at and now - w.live_started_at.replace(tzinfo=UTC) > VOD_WAIT + timedelta(hours=48):
                _save(w.id, status="idle", error="Kein neues VOD gefunden (VODs deaktiviert?).", last_checked_at=now)
            else:
                _save(w.id, last_checked_at=now)
    except ClipError as e:
        _save(w.id, status="error" if w.status != "waiting_vod" else "waiting_vod", error=e.message,
              last_checked_at=now)
    except Exception as e:  # nie den Watcher-Loop abbrechen
        log.exception("Auto-Watch %s", w.channel)
        _save(w.id, error=f"{type(e).__name__}: {e}", last_checked_at=now)


class Watcher:
    def __init__(self) -> None:
        self._task: asyncio.Task | None = None

    async def _loop(self) -> None:
        while True:
            with session_scope() as s:
                ids = [w.id for w in s.exec(select(Watch).where(Watch.enabled == True)).all()]  # noqa: E712
            for wid in ids:
                await asyncio.to_thread(poll_once, wid)
            await asyncio.sleep(max(30, get_settings().watch_interval))

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.get_running_loop().create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
            self._task = None


watcher = Watcher()
