"""REST-API und WebSocket."""
from __future__ import annotations

import asyncio
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from sqlmodel import Session, col, select

from ..analysis.faces import suggest_facecam, track_faces
from ..core.config import get_settings
from ..core.errors import ClipError, ErrorCode
from ..core.paths import project_dir
from ..db.models import Clip, Export, Job, Project
from ..db.session import get_session
from ..jobs.handlers import proxy_path
from ..jobs.manager import manager
from ..live.recorder import live_manager
from ..render.captions import STYLES
from ..sources.media import probe
from ..sources.url_parser import parse_source
from ..system.binaries import system_report
from . import schemas

router = APIRouter(prefix="/api")


def _get(s: Session, model, id_: str):
    obj = s.get(model, id_)
    if not obj:
        raise ClipError(ErrorCode.NOT_FOUND, f"{model.__name__} {id_} nicht gefunden.")
    return obj


def _json_file(path: Path) -> JSONResponse:
    if not path.exists():
        raise ClipError(ErrorCode.NOT_FOUND, "Noch nicht verfügbar.")
    return JSONResponse(json.loads(path.read_text(encoding="utf-8")))


# ------------------------------------------------------------------------------------------------ System
@router.get("/system")
async def system() -> dict:
    return await asyncio.to_thread(system_report)


@router.get("/settings")
def get_settings_api() -> dict:
    return get_settings().editable_dict()


@router.put("/settings")
def put_settings(values: dict) -> dict:
    try:
        get_settings().apply(values)
    except ValueError as e:
        raise ClipError(ErrorCode.INVALID_RANGE, "Ungültige Einstellung.", detail=str(e)) from e
    return get_settings().editable_dict()


@router.get("/caption-styles")
def caption_styles() -> list[dict]:
    return [{"id": s.id, "label": s.label} for s in STYLES.values()]


# ---------------------------------------------------------------------------------------------- Projekte
@router.post("/projects", status_code=201)
def create_project(body: schemas.ProjectCreate, s: Session = Depends(get_session)) -> Project:
    ref = parse_source(body.url)
    existing = s.exec(select(Project).where(Project.url == ref.url, Project.status != "error")).first()
    if existing:
        return existing
    p = Project(url=ref.url, platform=ref.platform, kind=ref.kind, source_id=ref.id,
                title=Path(ref.url).stem if ref.platform == "local" else "")
    if ref.kind == "live":
        raise ClipError(ErrorCode.CONFLICT, "Das ist ein Live-Kanal.", "Für Livestreams den Bereich 'Live' verwenden.")
    s.add(p)
    s.commit()
    s.refresh(p)
    manager.submit("ingest", p.id, {"auto_analyze": body.auto_analyze, "analyze_options": body.analyze_options})
    return p


@router.get("/projects")
def list_projects(s: Session = Depends(get_session)) -> list[dict]:
    projects = s.exec(select(Project).order_by(col(Project.created_at).desc())).all()
    counts: dict[str, int] = {}
    for c in s.exec(select(Clip)).all():
        counts[c.project_id] = counts.get(c.project_id, 0) + 1
    return [{**p.model_dump(mode="json"), "clip_count": counts.get(p.id, 0)} for p in projects]


@router.get("/projects/{pid}")
def get_project(pid: str, s: Session = Depends(get_session)) -> Project:
    return _get(s, Project, pid)


@router.delete("/projects/{pid}", status_code=204)
def delete_project(pid: str, s: Session = Depends(get_session)) -> None:
    p = _get(s, Project, pid)
    for j in s.exec(select(Job).where(Job.project_id == pid, col(Job.status).in_(["queued", "running"]))).all():
        manager.cancel(j.id)
    for e in s.exec(select(Export).where(Export.project_id == pid)).all():
        if e.path:
            shutil.rmtree(Path(e.path).parent, ignore_errors=True)
        s.delete(e)
    for c in s.exec(select(Clip).where(Clip.project_id == pid)).all():
        s.delete(c)
    s.delete(p)
    s.commit()
    shutil.rmtree(get_settings().projects_dir / pid, ignore_errors=True)


@router.post("/projects/{pid}/analyze")
def analyze_project(pid: str, opts: schemas.AnalyzeOptions, s: Session = Depends(get_session)) -> Job:
    p = _get(s, Project, pid)
    if not p.has_proxy:
        raise ClipError(ErrorCode.CONFLICT, "Projekt wird noch importiert.")
    return manager.submit("analyze", pid, opts.model_dump())


@router.post("/projects/{pid}/retry")
def retry_project(pid: str, s: Session = Depends(get_session)) -> Job:
    p = _get(s, Project, pid)
    p.status, p.error = "ingesting", None
    s.add(p)
    s.commit()
    return manager.submit("ingest", pid, {"auto_analyze": True})


@router.get("/projects/{pid}/media")
def project_media(pid: str, s: Session = Depends(get_session)) -> FileResponse:
    p = _get(s, Project, pid)
    path = proxy_path(p)
    if not p.has_proxy or not path.exists():
        raise ClipError(ErrorCode.NOT_FOUND, "Arbeitskopie noch nicht verfügbar.")
    return FileResponse(path, media_type="video/mp4")


@router.get("/projects/{pid}/thumb")
def project_thumb(pid: str, s: Session = Depends(get_session)) -> FileResponse:
    """Vorschaubild aus der Arbeitskopie (für lokale Dateien und Live-Clips ohne Plattform-Thumbnail)."""
    import subprocess

    from ..system.binaries import NO_WINDOW, ffmpeg_path

    p = _get(s, Project, pid)
    thumb = project_dir(pid) / "thumb.jpg"
    if not thumb.exists():
        src = proxy_path(p)
        if not p.has_proxy or not src.exists():
            raise ClipError(ErrorCode.NOT_FOUND, "Noch kein Vorschaubild.")
        subprocess.run([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{max(0.0, p.duration * 0.1):.2f}",
                        "-i", str(src), "-frames:v", "1", "-vf", "scale=640:-2", "-q:v", "4", str(thumb)],
                       capture_output=True, creationflags=NO_WINDOW, check=False)
        if not thumb.exists():
            raise ClipError(ErrorCode.NOT_FOUND, "Vorschaubild konnte nicht erzeugt werden.")
    return FileResponse(thumb, media_type="image/jpeg")


@router.get("/projects/{pid}/audio")
def project_audio(pid: str):
    return _json_file(project_dir(pid) / "audio.json")


@router.get("/projects/{pid}/transcript")
def project_transcript(pid: str):
    return _json_file(project_dir(pid) / "transcript.json")


@router.get("/projects/{pid}/analysis")
def project_analysis(pid: str):
    return _json_file(project_dir(pid) / "analysis.json")


@router.post("/projects/{pid}/facecam")
def detect_facecam(pid: str, body: dict, s: Session = Depends(get_session)) -> dict:
    """Schlägt ein Facecam-Rechteck für einen Zeitbereich vor (für das Split-Layout)."""
    p = _get(s, Project, pid)
    src = proxy_path(p)
    info = probe(src)
    start = float(body.get("start", 0))
    end = min(float(body.get("end", start + 20)), start + 30)
    tr = track_faces(src, start, end, info["width"], info["height"], fps=2)
    return {"facecam": suggest_facecam(tr["box"]), "coverage": tr["coverage"], "detector": tr["detector"]}


# -------------------------------------------------------------------------------------------------- Clips
@router.get("/projects/{pid}/clips")
def list_clips(pid: str, s: Session = Depends(get_session)) -> list[Clip]:
    return list(s.exec(select(Clip).where(Clip.project_id == pid).order_by(col(Clip.start))).all())


def _check_range(p: Project, start: float, end: float) -> None:
    if end <= start:
        raise ClipError(ErrorCode.INVALID_RANGE, "Das Ende muss nach dem Start liegen.")
    if p.duration and end > p.duration + 0.5:
        raise ClipError(ErrorCode.INVALID_RANGE, "Der Bereich liegt hinter dem Videoende.")
    if end - start > 3600:
        raise ClipError(ErrorCode.INVALID_RANGE, "Clips dürfen höchstens 60 Minuten lang sein.")


@router.post("/projects/{pid}/clips", status_code=201)
def create_clip(pid: str, body: schemas.ClipCreate, s: Session = Depends(get_session)) -> Clip:
    p = _get(s, Project, pid)
    _check_range(p, body.start, body.end)
    c = Clip(project_id=pid, title=body.title, start=body.start, end=body.end, settings=body.settings)
    s.add(c)
    s.commit()
    s.refresh(c)
    return c


@router.patch("/clips/{cid}")
def update_clip(cid: str, body: schemas.ClipUpdate, s: Session = Depends(get_session)) -> Clip:
    c = _get(s, Clip, cid)
    p = _get(s, Project, c.project_id)
    data = body.model_dump(exclude_none=True)
    start, end = data.get("start", c.start), data.get("end", c.end)
    _check_range(p, start, end)
    for k, v in data.items():
        setattr(c, k, v)
    if c.origin == "auto" and ("start" in data or "end" in data):
        c.origin = "manual"  # angepasste Vorschläge bleiben bei erneuter Analyse erhalten
    c.updated_at = datetime.now(UTC)
    s.add(c)
    s.commit()
    s.refresh(c)
    return c


@router.delete("/clips/{cid}", status_code=204)
def delete_clip(cid: str, s: Session = Depends(get_session)) -> None:
    s.delete(_get(s, Clip, cid))
    s.commit()


@router.post("/clips/{cid}/export", status_code=202)
def export_clip(cid: str, body: schemas.ExportRequest, s: Session = Depends(get_session)) -> Export:
    c = _get(s, Clip, cid)
    p = _get(s, Project, c.project_id)
    if body.layout == "split" and not body.facecam:
        raise ClipError(ErrorCode.INVALID_RANGE, "Für das Facecam-Layout bitte den Facecam-Bereich markieren.")
    settings = body.model_dump(mode="json")
    settings["quality"] = body.quality or get_settings().quality
    c.settings = settings
    s.add(c)
    ex = Export(clip_id=c.id, project_id=p.id, title=c.title, aspect=body.aspect, settings=settings)
    s.add(ex)
    s.commit()
    s.refresh(ex)
    job = manager.submit("render", p.id, {}, ref_id=ex.id)
    ex.job_id = job.id
    s.add(ex)
    s.commit()
    s.refresh(ex)
    return ex


# ------------------------------------------------------------------------------------------------ Exporte
@router.get("/exports")
def list_exports(project_id: str | None = None, s: Session = Depends(get_session)) -> list[dict]:
    q = select(Export).order_by(col(Export.created_at).desc())
    if project_id:
        q = q.where(Export.project_id == project_id)
    exports = s.exec(q).all()
    titles = {p.id: p.title for p in s.exec(select(Project)).all()}
    return [{**e.model_dump(mode="json"), "project_title": titles.get(e.project_id, "")} for e in exports]


def _export_file(e: Export, kind: str) -> Path:
    path = {"video": e.path, "thumb": e.thumb_path, "srt": e.srt_path}.get(kind, "")
    if not path or not Path(path).exists():
        raise ClipError(ErrorCode.NOT_FOUND, "Datei nicht vorhanden.")
    return Path(path)


@router.get("/exports/{eid}/file")
def export_file(eid: str, download: bool = False, s: Session = Depends(get_session)) -> FileResponse:
    e = _get(s, Export, eid)
    name = "".join(ch for ch in (e.title or "clip") if ch.isalnum() or ch in " -_").strip() or "clip"
    return FileResponse(_export_file(e, "video"), media_type="video/mp4",
                        filename=f"{name} ({e.aspect.replace(':', 'x')}).mp4" if download else None)


@router.get("/exports/{eid}/thumb")
def export_thumb(eid: str, s: Session = Depends(get_session)) -> FileResponse:
    return FileResponse(_export_file(_get(s, Export, eid), "thumb"), media_type="image/jpeg")


@router.get("/exports/{eid}/srt")
def export_srt(eid: str, s: Session = Depends(get_session)) -> FileResponse:
    e = _get(s, Export, eid)
    return FileResponse(_export_file(e, "srt"), media_type="application/x-subrip", filename=f"{e.title or 'clip'}.srt")


@router.post("/exports/{eid}/open-folder")
def open_folder(eid: str, s: Session = Depends(get_session)) -> dict:
    import platform
    import subprocess

    e = _get(s, Export, eid)
    folder = str(_export_file(e, "video").parent)
    system = platform.system()
    if system == "Windows":
        subprocess.Popen(["explorer", folder])
    elif system == "Darwin":
        subprocess.Popen(["open", folder])
    else:
        subprocess.Popen(["xdg-open", folder])
    return {"folder": folder}


@router.delete("/exports/{eid}", status_code=204)
def delete_export(eid: str, s: Session = Depends(get_session)) -> None:
    e = _get(s, Export, eid)
    if e.job_id:
        manager.cancel(e.job_id)
    shutil.rmtree(get_settings().exports_dir / e.id, ignore_errors=True)
    s.delete(e)
    s.commit()


# --------------------------------------------------------------------------------------------------- Jobs
@router.get("/jobs")
def list_jobs(active: bool = False, limit: int = 50, s: Session = Depends(get_session)) -> list[Job]:
    q = select(Job).order_by(col(Job.created_at).desc()).limit(limit)
    if active:
        q = q.where(col(Job.status).in_(["queued", "running"]))
    return list(s.exec(q).all())


@router.post("/jobs/{jid}/cancel")
def cancel_job(jid: str) -> dict:
    return {"cancelled": manager.cancel(jid)}


# --------------------------------------------------------------------------------------------------- Live
@router.get("/live")
def live_list() -> list[dict]:
    return [live_manager.get(sid).status() for sid in list(live_manager.sessions)]


@router.post("/live", status_code=201)
async def live_start(body: schemas.LiveStart) -> dict:
    sess = await asyncio.to_thread(live_manager.start, body.url, body.buffer_minutes)
    return sess.status()


@router.post("/live/{sid}/clip", status_code=201)
async def live_clip(sid: str, body: schemas.LiveClip, s: Session = Depends(get_session)) -> Project:
    path = await asyncio.to_thread(live_manager.clip_last, sid, body.seconds)
    sess = live_manager.get(sid)
    p = Project(url=str(path), platform="local", kind="file", source_id=path.stem,
                title=body.title or f"Live: {sess.channel} – {datetime.now().strftime('%H:%M:%S')}",
                channel=sess.channel, meta={"live_source": sess.url})
    s.add(p)
    s.commit()
    s.refresh(p)
    manager.submit("ingest", p.id, {"auto_analyze": True})
    return p


@router.delete("/live/{sid}", status_code=204)
async def live_stop(sid: str) -> None:
    await asyncio.to_thread(live_manager.stop, sid)


# ----------------------------------------------------------------------------------------------- WebSocket
@router.websocket("/ws")
async def ws(websocket: WebSocket) -> None:
    await websocket.accept()
    q = manager.subscribe()
    try:
        while True:
            event = await q.get()
            await websocket.send_json(event)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        manager.unsubscribe(q)
