"""Anbindung an das LifeOS-Dashboard: Freigabe der Adressen und Überblick für eine Kachel."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import func
from sqlmodel import Session, col, select

from ..core.config import get_settings
from ..db.models import Export, Job, Project, TikTokAccount, TikTokVideo, Watch
from ..db.session import get_session
from ..live import waiting
from ..live.recorder import live_manager
from ..publish.metadata import has_claude_access

_ORIGIN = re.compile(r"https?://[\w.\-]+(:\d+)?", re.ASCII)
JOB_LABELS = {"ingest": "Import", "analyze": "Analyse", "render": "Export", "captions": "Untertitel-Text"}


def dashboard_origins() -> list[str]:
    parts = (o.strip().rstrip("/") for o in get_settings().dashboard_origins.split(","))
    return [o for o in parts if _ORIGIN.fullmatch(o)]


def allow_dashboard(request: Request, response: Response) -> None:
    """CORS nur für einzelne Endpunkte: Das Dashboard darf diese lesen, aber nicht den Rest der ClipForge-API."""
    response.headers["Vary"] = "Origin"
    origin = request.headers.get("origin", "")
    if origin in dashboard_origins():
        response.headers["Access-Control-Allow-Origin"] = origin


def frame_policy() -> str:
    """Nur das Dashboard darf die ClipForge-Oberfläche einbetten, keine fremde Webseite."""
    return " ".join(["frame-ancestors 'self'", *dashboard_origins()])


router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/summary", dependencies=[Depends(allow_dashboard)])
def summary(request: Request, limit: int = 6, s: Session = Depends(get_session)) -> dict:
    """Alles für eine Übersichtskachel. `path` ist die passende Seite in ClipForge (für das eingebettete Panel)."""
    base = str(request.base_url).rstrip("/")
    limit = max(1, min(limit, 50))

    def count(model, *where) -> int:
        return s.exec(select(func.count()).select_from(model).where(*where)).one()

    jobs = s.exec(select(Job).where(col(Job.status).in_(("queued", "running"))).order_by(col(Job.created_at))).all()
    done = select(Export).where(Export.status == "done")
    top = s.exec(done.order_by(col(Export.virality).desc(), col(Export.created_at).desc()).limit(limit)).all()
    latest = s.exec(done.order_by(col(Export.created_at).desc()).limit(limit)).all()
    ids = {x.project_id for x in (*jobs, *top, *latest)}
    projects = {p.id: p for p in s.exec(select(Project).where(col(Project.id).in_(ids))).all()}
    titles = {pid: p.title for pid, p in projects.items()}

    def clip(e: Export) -> dict:
        p = projects.get(e.project_id)
        return {"id": e.id, "title": e.title, "project": titles.get(e.project_id, ""), "virality": round(e.virality),
                "channel": p.channel if p else "",
                "clip_created_at": p.meta.get("clip_created_at") if p else None,  # Zeitpunkt auf Twitch
                "aspect": e.aspect, "duration": e.duration, "created_at": e.created_at,
                "thumb_url": f"{base}/api/exports/{e.id}/thumb" if e.thumb_path else "",
                "video_url": f"{base}/api/exports/{e.id}/file", "published": len(e.published), "path": "/library"}

    watches = s.exec(select(Watch).order_by(col(Watch.created_at))).all()
    accounts = s.exec(select(TikTokAccount).order_by(col(TikTokAccount.created_at))).all()
    return {
        "projects": count(Project) - len(waiting.sorted_out(s)),
        "clips_done": count(Export, Export.status == "done"),
        "jobs": [{"id": j.id, "kind": j.kind, "label": JOB_LABELS.get(j.kind, j.kind), "status": j.status,
                  "progress": j.progress, "stage": j.stage, "project": titles.get(j.project_id, ""),
                  "path": f"/p/{j.project_id}" if j.project_id else "/projects"} for j in jobs],
        # Geholt, aber noch nicht erstellt: Einstellungen unter path, alle zusammen auf /live
        "waiting_clips": [{**{k: v for k, v in c.items() if k not in ("settings", "project_id")},
                           "thumb_url": f"{base}{c['thumb_url']}" if c["thumb_url"].startswith("/") else c["thumb_url"]}
                          for c in waiting.listing(s)],
        "top_clips": [clip(e) for e in top],
        "latest_clips": [clip(e) for e in latest],
        "connections": {
            "twitch": [{"channel": w.channel, "enabled": w.enabled, "status": w.status, "is_live": w.is_live,
                        "live_title": w.live_title, "error": w.error} for w in watches],
            "live_buffers": sum(1 for x in list(live_manager.sessions.values()) if x.status()["running"]),
            "tiktok": [{"id": a.id, "name": f"@{a.username}" if a.username else a.display_name, "error": a.error,
                        "synced_at": a.synced_at,
                        "views": s.exec(select(func.sum(TikTokVideo.views)).where(TikTokVideo.account_id == a.id)).one()}
                       for a in accounts],
            "claude": has_claude_access(),
        },
    }
