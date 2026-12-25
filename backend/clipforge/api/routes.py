"""REST-API und WebSocket."""
from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from sqlmodel import Session, col, select

from ..analysis import vocab
from ..analysis.faces import suggest_facecam, track_faces
from ..analysis.virality import ProjectSignals, explain
from ..core.config import get_settings
from ..core.errors import ClipError, ErrorCode
from ..core.paths import project_dir
from ..db.models import Clip, Export, Job, Project, Watch
from ..db.session import get_session, session_scope
from ..feedback import stats as feedback
from ..jobs.handlers import proxy_path
from ..jobs.manager import manager
from ..live import waiting
from ..live import watcher as watch_mod
from ..live.recorder import live_manager
from ..publish.metadata import generate_post
from ..render.captions import ANIMATIONS, DEFAULT_STYLE, FONTS, STYLES, style_info
from ..render.pipeline import captions_file, save_captions, saved_captions
from ..render.preview import render_preview
from ..social import drafts, phone
from ..sources.media import probe
from ..sources.url_parser import parse_source
from ..system.binaries import NO_WINDOW, ffmpeg_path, system_report
from . import schemas
from .dashboard import allow_dashboard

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
@router.get("/ping", dependencies=[Depends(allow_dashboard)])
def ping() -> dict:
    """Leichtgewichtiger Lebenszeichen-Check (Startskript und LifeOS-Dashboard: läuft ClipForge schon?)."""
    return {"app": "clipforge"}


@router.get("/system")
async def system() -> dict:
    return await asyncio.to_thread(system_report)


SECRET_KEYS = ("anthropic_api_key", "youtube_api_key", "tiktok_client_secret")
MASK = "••••"


def _public_settings() -> dict:
    d = get_settings().editable_dict()
    for k in SECRET_KEYS:
        if d.get(k):
            d[k] = MASK + d[k][-4:]  # Schlüssel verlassen den Server nie im Klartext
    return d


@router.get("/settings")
def get_settings_api() -> dict:
    return _public_settings()


@router.put("/settings")
def put_settings(values: dict) -> dict:
    values = {k: v for k, v in values.items() if not (k in SECRET_KEYS and str(v).startswith(MASK))}
    try:
        get_settings().apply(values)
    except ValueError as e:
        raise ClipError(ErrorCode.INVALID_RANGE, "Ungültige Einstellung.", detail=str(e)) from e
    return _public_settings()


@router.get("/caption-styles")
def caption_styles() -> dict:
    """Presets mit ihren Standardwerten, wählbare Schriften und Animationen (für Galerie und Anpassen-Panel)."""
    return {"styles": [style_info(st) for st in STYLES.values()],
            "fonts": [{"id": f.id, "label": f.label, "family": f.ass} for f in FONTS.values()],
            "animations": list(ANIMATIONS)}


@router.get("/caption-preview")
def caption_preview(style: str = DEFAULT_STYLE, opts: str = "", anim: str = "auto", glass: str = "dark",
                    aspect: str = "9:16", layout: str = "crop", headline: str = "", clip: str | None = None, tile: bool = False,
                    s: Session = Depends(get_session)) -> Response:
    """Standbild des Stils in echter Render-Darstellung (libass + Glas), optional auf einem Bild aus dem Clip.

    GET statt POST, damit die Oberfläche das Bild direkt als <img src> laden und der Browser es cachen kann.
    """
    try:
        body = schemas.CaptionPreview(captions=style, caption_opts=json.loads(opts) if opts else None,
                                      word_anim=anim, glass_mode=glass, aspect=aspect, clip_id=clip, layout=layout, headline=headline)
    except ValueError as e:
        raise ClipError(ErrorCode.INVALID_RANGE, "Ungültige Vorschau-Parameter.", detail=str(e)) from e
    bg = None
    if body.clip_id:
        c = _get(s, Clip, body.clip_id)
        bg = _preview_background(c, _get(s, Project, c.project_id))
    img = render_preview(body.captions, body.caption_opts.model_dump() if body.caption_opts else None,
                         body.word_anim, body.glass_mode, body.aspect, bg,
                         get_settings().data_dir / "cache" / "caption-previews", tile=tile, layout=body.layout, headline=body.headline)
    return Response(img, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


def _preview_background(c: Clip, p: Project) -> Path | None:
    """Einzelbild aus der Clipmitte (vom Proxy), einmal pro Clip zwischengespeichert."""
    pdir = project_dir(c.project_id)
    out = pdir / "frames" / f"preview_{c.id}_{int((c.start + c.end) * 5)}.jpg"
    if out.exists():
        return out
    src = proxy_path(p)
    if not src.exists():
        src = Path(p.url) if p.url and Path(p.url).exists() else None
    if not src:
        return None
    out.parent.mkdir(exist_ok=True)
    subprocess.run([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{(c.start + c.end) / 2:.2f}",
                    "-i", str(src), "-frames:v", "1", "-q:v", "3", str(out)], capture_output=True, timeout=30,
                   creationflags=NO_WINDOW)
    return out if out.exists() else None


# ---------------------------------------------------------------------------------------------- Projekte
@router.post("/projects", status_code=201)
def create_project(body: schemas.ProjectCreate, s: Session = Depends(get_session)) -> Project:
    ref = parse_source(body.url)
    existing = s.exec(select(Project).where(Project.url == ref.url, Project.status != "error")).first()
    if existing:
        if existing.meta.get("watch_id"):  # selbst eingefügt: nicht mehr als aussortiert ausblenden
            existing.meta = {**existing.meta, "kept": True}
            s.add(existing)
            s.commit()
            s.refresh(existing)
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
    hidden = waiting.sorted_out(s)
    return [{**p.model_dump(mode="json"), "clip_count": counts.get(p.id, 0),
             "sorted_out_clip": hidden.get(p.id)} for p in projects]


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
    # Letzten abgebrochenen Import/Analyse-Job fortsetzen (Download, Transkript etc. laufen ab dem Checkpoint weiter)
    last = s.exec(select(Job).where(Job.project_id == pid, col(Job.kind).in_(["ingest", "analyze"]))
                  .order_by(col(Job.created_at).desc())).first()
    if last and last.status in ("error", "cancelled"):
        p.status = "analyzing" if last.kind == "analyze" else "ingesting"
        s.add(p)
        s.commit()
        return manager.resume(last.id)
    s.commit()
    return manager.submit("ingest", pid, {"auto_analyze": True})


@router.post("/projects/{pid}/restore-media")
def restore_media(pid: str, s: Session = Depends(get_session)) -> Job:
    """Arbeitskopie neu laden, nachdem das Aufräumen sie gelöscht hat. Analyse und Clips bleiben erhalten."""
    p = _get(s, Project, pid)
    if p.has_proxy and proxy_path(p).exists():
        raise ClipError(ErrorCode.CONFLICT, "Die Arbeitskopie ist vorhanden.")
    p.status, p.error = "ingesting", None
    s.add(p)
    s.commit()
    return manager.submit("ingest", pid, {"auto_analyze": False, "restore": True})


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
def list_clips(pid: str, sort: str = "virality", s: Session = Depends(get_session)) -> list[Clip]:
    order = [col(Clip.virality).desc(), col(Clip.start)] if sort == "virality" else [col(Clip.start)]
    clips = list(s.exec(select(Clip).where(Clip.project_id == pid).order_by(*order)).all())
    stale = [c for c in clips if c.virality_info and not c.virality_info.get("factors")]
    if stale:  # Bewertungen aus älteren Versionen einmalig mit Begründung neu berechnen
        sig = ProjectSignals(project_dir(pid))
        for c in stale:
            r = sig.score(c.start, c.end) if sig.curve.size else explain(c.virality_info, c.virality)
            c.virality, c.virality_info = r["score"] if sig.curve.size else c.virality, r
            s.add(c)
            _sync_exports(s, c)
        s.commit()
        if sort == "virality":
            clips.sort(key=lambda c: (-c.virality, c.start))
    return clips


def _rate(c: Clip) -> None:
    """Viralitäts-Score aus den gespeicherten Projektsignalen neu berechnen."""
    r = ProjectSignals(project_dir(c.project_id)).score(c.start, c.end)
    c.virality, c.virality_info = r["score"], r


def _sync_exports(s: Session, c: Clip) -> None:
    """Exporte übernehmen den neuen Score, solange der Clipbereich seit dem Export unverändert ist."""
    for e in s.exec(select(Export).where(Export.clip_id == c.id)).all():
        if e.settings.get("range") == [c.start, c.end]:
            e.virality, e.virality_info = c.virality, c.virality_info
            s.add(e)


@router.post("/projects/{pid}/rescore")
def rescore_project(pid: str, s: Session = Depends(get_session)) -> list[Clip]:
    _get(s, Project, pid)
    sig = ProjectSignals(project_dir(pid))
    clips = s.exec(select(Clip).where(Clip.project_id == pid)).all()
    for c in clips:
        r = sig.score(c.start, c.end)
        c.virality, c.virality_info = r["score"], r
        s.add(c)
        _sync_exports(s, c)
    s.commit()
    return sorted(clips, key=lambda c: -c.virality)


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
    _rate(c)
    s.add(c)
    s.commit()
    s.refresh(c)
    return c


@router.patch("/clips/{cid}")
def update_clip(cid: str, body: schemas.ClipUpdate, s: Session = Depends(get_session)) -> Clip:
    c = _get(s, Clip, cid)
    p = _get(s, Project, c.project_id)
    data = body.model_dump(exclude_none=True)
    if data.pop("waiting", c.waiting) and not c.waiting:
        waiting.hold(s, c, data.pop("settings", None))
    elif body.waiting is False:
        c.waiting = False
    start, end = data.get("start", c.start), data.get("end", c.end)
    _check_range(p, start, end)
    for k, v in data.items():
        setattr(c, k, v)
    if c.origin == "auto" and ("start" in data or "end" in data):
        c.origin = "manual"  # angepasste Vorschläge bleiben bei erneuter Analyse erhalten
    if "start" in data or "end" in data:
        _rate(c)
    c.updated_at = datetime.now(UTC)
    s.add(c)
    s.commit()
    s.refresh(c)
    return c


@router.post("/clips/{cid}/post")
def generate_clip_post(cid: str, ai: bool = True, s: Session = Depends(get_session)) -> Clip:
    """Titel, Beschreibung und Hashtags (neu) erzeugen."""
    c = _get(s, Clip, cid)
    p = _get(s, Project, c.project_id)
    tfile = project_dir(p.id) / "transcript.json"
    segments = json.loads(tfile.read_text(encoding="utf-8"))["segments"] if tfile.exists() else None
    c.post = generate_post(p.model_dump(mode="json"), {"start": c.start, "end": c.end, "title": c.title}, segments,
                           c.virality_info, allow_ai=ai)
    s.add(c)
    s.commit()
    s.refresh(c)
    return c


@router.get("/clips/{cid}/captions")
def get_captions(cid: str, s: Session = Depends(get_session)) -> dict:
    """Geprüfter Untertitel-Text des Clips; segments=None, wenn noch keiner erzeugt wurde oder der Bereich nicht passt."""
    c = _get(s, Clip, cid)
    data = saved_captions(c.project_id, c)
    return data or {"start": c.start, "end": c.end, "edited": False, "segments": None}


@router.post("/clips/{cid}/captions/prepare", status_code=202)
def prepare_clip_captions(cid: str, s: Session = Depends(get_session)) -> Job:
    c = _get(s, Clip, cid)
    return manager.submit("captions", c.project_id, {}, ref_id=c.id)


@router.put("/clips/{cid}/captions")
def put_captions(cid: str, body: schemas.CaptionText, s: Session = Depends(get_session)) -> dict:
    c = _get(s, Clip, cid)
    before = saved_captions(c.project_id, c)
    data = save_captions(c.project_id, c, [seg.model_dump() for seg in body.segments], edited=True)
    if before:
        vocab.learn(_get(s, Project, c.project_id).channel, before["segments"], data["segments"])
    return data


@router.delete("/clips/{cid}/captions", status_code=204)
def delete_captions(cid: str, s: Session = Depends(get_session)) -> None:
    c = _get(s, Clip, cid)
    captions_file(c.project_id, c.id).unlink(missing_ok=True)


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
    if body.captions != "none" and body.captions not in STYLES:
        raise ClipError(ErrorCode.INVALID_RANGE, f"Unbekannter Untertitel-Stil {body.captions}")
    settings = body.model_dump(mode="json")
    settings["quality"] = body.quality or get_settings().quality
    settings["range"] = [c.start, c.end]
    title = waiting.title(c) if c.waiting else c.title
    c.settings, c.waiting = settings, False
    s.add(c)
    ex = Export(clip_id=c.id, project_id=p.id, title=title, aspect=body.aspect, settings=settings,
                virality=c.virality, virality_info=c.virality_info)
    s.add(ex)
    s.commit()
    s.refresh(ex)
    job = manager.submit("render", p.id, {}, ref_id=ex.id)
    ex.job_id = job.id
    s.add(ex)
    s.commit()
    s.refresh(ex)
    return ex


# ------------------------------------------------------------------------------------------ Wartende Clips
@router.get("/waiting")
def list_waiting(removed: bool = False, s: Session = Depends(get_session)) -> list[dict]:
    """Geholte Clips, die noch nicht erstellt sind; removed=true: aussortierte, zum Zurückholen."""
    return waiting.listing(s, removed)


@router.put("/waiting/settings")
def set_waiting_settings(body: schemas.WaitingSettings, s: Session = Depends(get_session)) -> dict:
    return {"updated": waiting.apply(s, body.settings.model_dump(mode="json"), body.future)}


@router.post("/waiting/export", status_code=202)
def export_waiting(body: schemas.WaitingExport, s: Session = Depends(get_session)) -> list[Export]:
    """Wartende Clips mit ihren jeweiligen Einstellungen erstellen."""
    chosen = [c.id for c, _ in waiting.rows(s) if body.clip_ids is None or c.id in body.clip_ids]
    return [export_clip(cid, schemas.ExportRequest.model_validate(waiting.usable(_get(s, Clip, cid).settings)), s)
            for cid in chosen]


# ------------------------------------------------------------------------------------------------ Exporte
@router.get("/exports")
def list_exports(project_id: str | None = None, sort: str = "virality",
                 s: Session = Depends(get_session)) -> list[dict]:
    q = (select(Export).order_by(col(Export.virality).desc(), col(Export.created_at).desc()) if sort == "virality"
         else select(Export).order_by(col(Export.created_at).desc()))
    if project_id:
        q = q.where(Export.project_id == project_id)
    exports = s.exec(q).all()
    titles = {p.id: p.title for p in s.exec(select(Project)).all()}
    return [{**e.model_dump(mode="json"), "virality_info": explain(e.virality_info, e.virality),
             "project_title": titles.get(e.project_id, "")} for e in exports]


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


@router.put("/exports/{eid}/volume")
def change_export_volume(eid: str, body: schemas.VolumeChange, s: Session = Depends(get_session)) -> Export:
    """Lautstärke des fertigen Videos ändern, ohne es neu zu erstellen."""
    from ..render import volume

    e = _get(s, Export, eid)
    if e.status != "done":
        raise ClipError(ErrorCode.CONFLICT, "Das Video ist noch nicht fertig.")
    path, settings = volume.change(_export_file(e, "video"), e.settings, body.volume)
    e.path, e.settings, e.size_bytes = str(path), settings, path.stat().st_size
    s.add(e)
    s.commit()
    s.refresh(e)
    return e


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


@router.post("/jobs/{jid}/resume")
def resume_job(jid: str, s: Session = Depends(get_session)) -> Job:
    """Abgebrochenen/fehlgeschlagenen Job ab dem letzten Zwischenstand fortsetzen."""
    job = _get(s, Job, jid)
    if job.kind == "render" and job.ref_id:
        return resume_export(job.ref_id, s)
    if job.project_id and job.kind in ("ingest", "analyze"):
        p = s.get(Project, job.project_id)
        if p:
            p.status, p.error = ("analyzing" if job.kind == "analyze" else "ingesting"), None
            s.add(p)
            s.commit()
    return manager.resume(jid)


@router.post("/exports/{eid}/resume")
def resume_export(eid: str, s: Session = Depends(get_session)) -> Job:
    e = _get(s, Export, eid)
    if e.status not in ("error", "cancelled"):
        raise ClipError(ErrorCode.CONFLICT, "Nur fehlgeschlagene oder abgebrochene Exporte lassen sich fortsetzen.")
    e.status, e.error = "queued", None
    s.add(e)
    s.commit()
    return manager.resume(e.job_id)


# ------------------------------------------------------------------------------------------------ Speicher
@router.get("/storage")
async def storage_usage() -> dict:
    from ..system import cleanup

    return await asyncio.to_thread(cleanup.usage)


@router.post("/storage/cleanup")
async def storage_cleanup(dry_run: bool = False) -> dict:
    from ..system import cleanup

    return await asyncio.to_thread(cleanup.run, dry_run)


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


# ------------------------------------------------------------------------------------------------ Auto-Watch
@router.get("/watches")
def list_watches(s: Session = Depends(get_session)) -> list[Watch]:
    return list(s.exec(select(Watch).order_by(col(Watch.created_at))).all())


@router.post("/watches", status_code=201)
def create_watch(body: schemas.WatchCreate, s: Session = Depends(get_session)) -> Watch:
    ch = watch_mod.normalize_channel(body.channel)
    if s.exec(select(Watch).where(Watch.channel == ch)).first():
        raise ClipError(ErrorCode.CONFLICT, f"{ch} wird bereits beobachtet.")
    if body.export_settings:
        schemas.ExportRequest.model_validate(body.export_settings)
    if body.tiktok_account_id:
        drafts.require_account(s, body.tiktok_account_id)
    w = Watch(channel=ch, auto_export=body.auto_export, top_n=body.top_n, min_virality=body.min_virality,
              export_settings=body.export_settings, mode=body.mode, clips_per_day=body.clips_per_day,
              review=body.review,
              tiktok_account_id=body.tiktok_account_id,
              tiktok_handle=phone.HANDLES.get(ch, "") if body.tiktok_handle is None
              else phone.clean_handle(body.tiktok_handle))
    s.add(w)
    s.commit()
    s.refresh(w)
    return w


@router.patch("/watches/{wid}")
def update_watch(wid: str, body: schemas.WatchUpdate, s: Session = Depends(get_session)) -> Watch:
    w = _get(s, Watch, wid)
    data = body.model_dump(exclude_none=True)
    if data.get("export_settings"):
        schemas.ExportRequest.model_validate(data["export_settings"])
    if data.get("tiktok_account_id"):
        drafts.require_account(s, data["tiktok_account_id"])
    if "tiktok_handle" in data:
        data["tiktok_handle"] = phone.clean_handle(data["tiktok_handle"])
    if data.get("mode", w.mode) != w.mode:
        w.status, w.is_live, w.error = "idle", False, ""
    for k, v in data.items():
        setattr(w, k, v)
    s.add(w)
    s.commit()
    s.refresh(w)
    return w


@router.delete("/watches/{wid}", status_code=204)
def delete_watch(wid: str, s: Session = Depends(get_session)) -> None:
    s.delete(_get(s, Watch, wid))
    s.commit()


@router.post("/watches/{wid}/check")
async def check_watch(wid: str, extra: bool = False) -> Watch:
    """Sofort prüfen; extra=true sucht im Clip-Modus einen zusätzlichen Clip, auch wenn das Tageskontingent weg ist."""
    await asyncio.to_thread(watch_mod.poll_once, wid, False, extra)
    with session_scope() as s:
        return _get(s, Watch, wid)


@router.post("/watches/{wid}/process-latest")
async def process_latest_vod(wid: str) -> dict:
    """Das neueste VOD jetzt verarbeiten (z. B. direkt nach dem Hinzufügen eines Kanals)."""
    with session_scope() as s:
        w = Watch.model_validate(_get(s, Watch, wid).model_dump())
    vod = await asyncio.to_thread(watch_mod.latest_vod, w.channel)
    if not vod:
        raise ClipError(ErrorCode.VIDEO_UNAVAILABLE, f"{w.channel} hat keine abrufbaren VODs.",
                        "VODs müssen im Twitch-Kanal aktiviert und öffentlich sein.")
    pid = watch_mod.start_vod_pipeline(w, vod)
    with session_scope() as s:
        ww = s.get(Watch, wid)
        ww.last_vod_id, ww.last_project_id = vod["id"], pid
        s.add(ww)
        s.commit()
    return {"project_id": pid, "vod": vod}


# ------------------------------------------------------------------------------------------------ Score-Feedback
@router.post("/exports/{eid}/published")
async def add_published(eid: str, body: schemas.PublishedAdd) -> dict:
    url = body.url.strip()
    platform = feedback.detect_platform(url)
    with session_scope() as s:
        e = _get(s, Export, eid)
        if any(p["url"] == url for p in e.published):
            raise ClipError(ErrorCode.CONFLICT, "Dieser Link ist schon eingetragen.")
        e.published = [*e.published, {"platform": platform, "url": url, "views": None}]
        s.add(e)
        s.commit()
    res = await asyncio.to_thread(feedback.refresh_export, eid)
    await asyncio.to_thread(feedback.calibrate)
    return res


@router.delete("/exports/{eid}/published")
def remove_published(eid: str, url: str, s: Session = Depends(get_session)) -> Export:
    e = _get(s, Export, eid)
    e.published = [p for p in e.published if p["url"] != url]
    s.add(e)
    s.commit()
    s.refresh(e)
    return e


@router.post("/exports/{eid}/stats")
async def refresh_stats(eid: str) -> dict:
    return await asyncio.to_thread(feedback.refresh_export, eid)


@router.get("/feedback")
def feedback_status() -> dict:
    return feedback.calibration_status()


@router.post("/feedback/calibrate")
async def feedback_calibrate() -> dict:
    await asyncio.to_thread(feedback.calibrate)
    return feedback.calibration_status()


@router.post("/feedback/refresh")
async def feedback_refresh() -> dict:
    n = await asyncio.to_thread(feedback.refresh_all)
    return {**feedback.calibration_status(), "refreshed": n}
