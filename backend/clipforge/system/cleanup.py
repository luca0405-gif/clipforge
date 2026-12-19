"""Speicherplatz: Belegung messen und nach Regeln aufräumen.

Gelöscht werden nur Dinge, die ClipForge selbst erzeugt hat und die sich wiederherstellen lassen:
- Zwischendateien (abgebrochene Downloads, Render-Zwischenstände, temporäre WAVs, Vorschau-Cache),
- verwaiste Ordner von gelöschten Projekten/Exporten,
- Arbeitskopien (Quellvideos) inaktiver Projekte. Analyse, Transkript, Clips und Scores bleiben erhalten;
  die Arbeitskopie lässt sich jederzeit mit „Quelle neu laden“ zurückholen.
Fertige Exporte (clip.mp4, Vorschaubild, SRT) werden nie automatisch gelöscht.
"""
from __future__ import annotations

import asyncio
import logging
import shutil
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from sqlmodel import select

from ..core.config import get_settings
from ..db.models import Clip, Export, Job, Project
from ..db.session import session_scope

log = logging.getLogger("clipforge.cleanup")

PROJECT_TEMP = ("*.part", "*.ytdl", "*.part-Frag*", "range_*.wav", "transcript_resume.wav", "*.tmp")
EXPORT_KEEP = {"clip.mp4", "thumb.jpg", "captions.srt"}
SOURCE_FILES = ("proxy.mp4", "proxy.mkv", "proxy.webm")
PREVIEW_CACHE_DAYS = 7


@dataclass
class Item:
    path: str
    bytes: int
    kind: str  # temp | orphan | source | cache
    reason: str


@dataclass
class Report:
    dry_run: bool
    items: list[Item] = field(default_factory=list)

    @property
    def freed(self) -> int:
        return sum(i.bytes for i in self.items)

    def as_dict(self) -> dict:
        by: dict[str, int] = {}
        for i in self.items:
            by[i.kind] = by.get(i.kind, 0) + i.bytes
        return {"dry_run": self.dry_run, "freed_bytes": self.freed, "by_kind": by, "count": len(self.items),
                "items": [i.__dict__ for i in sorted(self.items, key=lambda x: -x.bytes)[:200]]}


def _size(p: Path) -> int:
    if p.is_file():
        try:
            return p.stat().st_size
        except OSError:
            return 0
    total = 0
    for f in p.rglob("*"):
        try:
            if f.is_file():
                total += f.stat().st_size
        except OSError:
            pass
    return total


def _age_h(p: Path) -> float:
    try:
        return (time.time() - p.stat().st_mtime) / 3600
    except OSError:
        return 0.0


def _busy() -> tuple[set[str], set[str]]:
    """Projekte und Exporte mit laufenden oder wartenden Jobs – die werden nie angefasst."""
    with session_scope() as s:
        jobs = s.exec(select(Job).where(Job.status.in_(["queued", "running"]))).all()  # type: ignore[attr-defined]
        return {j.project_id for j in jobs}, {j.ref_id for j in jobs if j.kind == "render"}


def _last_activity(s, p: Project) -> datetime:
    times = [p.updated_at or p.created_at]
    for c in s.exec(select(Clip).where(Clip.project_id == p.id)).all():
        times.append(getattr(c, "updated_at", None) or c.created_at)
    for e in s.exec(select(Export).where(Export.project_id == p.id)).all():
        times.append(e.created_at)
    times = [t if t.tzinfo else t.replace(tzinfo=UTC) for t in times if t]
    return max(times)


def usage() -> dict:
    st = get_settings()
    projects = _size(st.projects_dir) if st.projects_dir.exists() else 0
    sources = sum(_size(f) for pat in SOURCE_FILES for f in st.projects_dir.glob(f"*/{pat}")) \
        if st.projects_dir.exists() else 0
    exports = _size(st.exports_dir) if st.exports_dir.exists() else 0
    cache = _size(st.data_dir / "cache") if (st.data_dir / "cache").exists() else 0
    live = _size(st.data_dir / "live") if (st.data_dir / "live").exists() else 0
    models = _size(st.models_dir) if st.models_dir.exists() else 0
    try:
        disk = shutil.disk_usage(st.data_dir)
        free, total_disk = disk.free, disk.total
    except OSError:
        free = total_disk = 0
    preview = plan(dry_run=True)
    return {"sources": sources, "analysis": projects - sources, "exports": exports, "cache": cache, "live": live,
            "models": models, "total": projects + exports + cache + live + models, "disk_free": free,
            "disk_total": total_disk, "reclaimable": preview.freed, "reclaimable_by_kind": preview.as_dict()["by_kind"],
            "rules": {k: getattr(get_settings(), k) for k in
                      ("cleanup_auto", "keep_sources_days", "temp_max_age_hours", "storage_limit_gb")},
            "last_run": _last_run}


def plan(dry_run: bool = True, include_sources: bool = True) -> Report:
    """Ermittelt (und löscht ohne dry_run), was nach den Regeln weg darf."""
    st = get_settings()
    rep = Report(dry_run=dry_run)
    busy_projects, busy_exports = _busy()
    temp_h = max(1, st.temp_max_age_hours)

    def drop(p: Path, kind: str, reason: str) -> None:
        size = _size(p)
        if size == 0 and not p.is_dir():
            return
        rep.items.append(Item(str(p), size, kind, reason))
        if not dry_run:
            try:
                shutil.rmtree(p) if p.is_dir() else p.unlink(missing_ok=True)
            except OSError as e:
                log.warning("Konnte %s nicht löschen: %s", p, e)

    with session_scope() as s:
        projects = {p.id: p for p in s.exec(select(Project)).all()}
        exports = {e.id: e for e in s.exec(select(Export)).all()}

        # 1) Projektordner: Waisen und Zwischendateien
        if st.projects_dir.exists():
            for d in st.projects_dir.iterdir():
                if not d.is_dir():
                    continue
                if d.name not in projects:
                    if _age_h(d) > 1:
                        drop(d, "orphan", "Projekt wurde gelöscht")
                    continue
                if d.name in busy_projects:
                    continue
                for pat in PROJECT_TEMP:
                    for f in d.glob(pat):
                        if _age_h(f) >= temp_h:
                            drop(f, "temp", "Abgebrochener Download oder Zwischendatei")

        # 2) Exportordner: Render-Zwischenstände fertiger Exporte, Waisen
        if st.exports_dir.exists():
            for d in st.exports_dir.iterdir():
                if not d.is_dir():
                    continue
                ex = exports.get(d.name)
                if not ex:
                    if _age_h(d) > 1:
                        drop(d, "orphan", "Export wurde gelöscht")
                    continue
                if d.name in busy_exports:
                    continue
                finished = ex.status == "done"
                stale = ex.status in ("error", "cancelled") and _age_h(d) >= temp_h * 7
                for f in d.iterdir():
                    if f.name in EXPORT_KEEP:
                        continue
                    if finished or stale:
                        drop(f, "temp", "Render-Zwischenstand" if finished else "Zwischenstand eines alten Fehlversuchs")

        # 3) Caches und alte Live-Puffer
        cache = st.data_dir / "cache"
        if cache.exists():
            for f in cache.rglob("*"):
                if f.is_file() and _age_h(f) >= PREVIEW_CACHE_DAYS * 24:
                    drop(f, "cache", "Vorschau-Cache")
        live = st.data_dir / "live"
        if live.exists():
            from ..live.recorder import live_manager

            active = set(live_manager.sessions)
            for d in live.iterdir():
                if d.is_dir() and d.name not in active and _age_h(d) >= temp_h:
                    drop(d, "temp", "Live-Puffer einer beendeten Aufnahme")

        # 4) Quellvideos inaktiver Projekte
        if include_sources:
            now = datetime.now(UTC)
            candidates = []
            for p in projects.values():
                if p.id in busy_projects or p.status in ("ingesting", "analyzing"):
                    continue
                pdir = st.projects_dir / p.id
                files = [pdir / n for n in SOURCE_FILES if (pdir / n).exists()]
                current = Path(p.meta.get("proxy_path") or pdir / "proxy.mp4")
                if not files or current.parent.resolve() != pdir.resolve():
                    continue  # eigene lokale Dateien des Nutzers werden nie angefasst
                idle_days = (now - _last_activity(s, p)).total_seconds() / 86400
                candidates.append((idle_days, p, files))
            candidates.sort(key=lambda c: -c[0])
            removed: set[str] = set()
            keep = st.keep_sources_days
            for idle, p, files in candidates:
                if keep > 0 and idle >= keep:
                    for f in files:
                        drop(f, "source", f"Quelle von „{p.title}“, {int(idle)} Tage nicht benutzt")
                    removed.add(p.id)
            # Speicherlimit: weitere Quellen löschen, die am längsten unbenutzten zuerst
            limit = st.storage_limit_gb * 1024 ** 3
            if limit > 0:
                used = sum(_size(x) for x in (st.projects_dir, st.exports_dir, st.data_dir / "cache")
                           if x.exists())
                if dry_run:
                    used -= rep.freed
                for _idle, p, files in candidates:
                    if used <= limit:
                        break
                    if p.id in removed:
                        continue
                    for f in files:
                        size = _size(f)
                        drop(f, "source", f"Speicherlimit {st.storage_limit_gb:g} GB – Quelle von „{p.title}“")
                        used -= size
                    removed.add(p.id)
            if not dry_run:
                for pid in removed:
                    p = s.get(Project, pid)
                    if p:
                        p.has_proxy = False
                        p.meta = {**p.meta, "proxy_path": "", "source_removed_at": now.isoformat()}
                        s.add(p)
                s.commit()
    return rep


_last_run: dict | None = None


def run(dry_run: bool = False) -> dict:
    global _last_run
    rep = plan(dry_run=dry_run)
    res = rep.as_dict()
    if not dry_run:
        _last_run = {"at": datetime.now(UTC).isoformat(), "freed_bytes": rep.freed, "count": len(rep.items)}
        if rep.items:
            log.info("Aufgeräumt: %d Einträge, %.1f MB", len(rep.items), rep.freed / 1e6)
    return res


class Janitor:
    """Räumt beim Start und danach alle 6 Stunden automatisch auf (abschaltbar in den Einstellungen)."""

    def __init__(self) -> None:
        self._task: asyncio.Task | None = None

    async def _loop(self) -> None:
        await asyncio.sleep(30)
        while True:
            if get_settings().cleanup_auto:
                try:
                    await asyncio.to_thread(run, False)
                except Exception:
                    log.exception("Aufräumen fehlgeschlagen")
            await asyncio.sleep(6 * 3600)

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


janitor = Janitor()
