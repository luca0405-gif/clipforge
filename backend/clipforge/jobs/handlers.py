"""Job-Handler: ingest (Metadaten + Proxy + Waveform), analyze (Highlights), render (Export)."""
from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from sqlmodel import col, select

from ..analysis import ai_select, vocab
from ..analysis import signals as sig
from ..analysis.audio import analyze_audio
from ..analysis.audio_events import detect_events
from ..analysis.scenes import detect_scenes
from ..analysis.scorer import Highlight, find_highlights
from ..analysis.transcript import pick_model, transcribe
from ..analysis.virality import ProjectSignals
from ..core.config import get_settings
from ..core.errors import ClipError, ErrorCode
from ..core.paths import project_dir
from ..db.models import Clip, Export, Project
from ..db.session import session_scope
from ..publish.metadata import generate_post
from ..render.pipeline import prepare_captions, render_export
from ..social import drafts
from ..sources import ytdlp
from ..sources.media import check_disk, probe, run_ffmpeg
from ..sources.twitch_chat import download_chat, load_messages
from ..sources.url_parser import parse_source
from .manager import JobContext, JobManager

log = logging.getLogger("clipforge.handlers")


def _save_project(project_id: str, **fields: Any) -> Project:
    with session_scope() as s:
        p = s.get(Project, project_id)
        if not p:
            raise ClipError(ErrorCode.NOT_FOUND, "Projekt wurde gelöscht.")
        for k, v in fields.items():
            setattr(p, k, v)
        p.updated_at = datetime.now(UTC)
        s.add(p)
        s.commit()
        s.refresh(p)
        return p


def _load_project(project_id: str) -> Project:
    with session_scope() as s:
        p = s.get(Project, project_id)
        if not p:
            raise ClipError(ErrorCode.NOT_FOUND, "Projekt nicht gefunden.")
        return p


def proxy_path(project: Project) -> Path:
    return Path(project.meta.get("proxy_path") or project_dir(project.id) / "proxy.mp4")


def _valid_proxy(project: Project) -> Path | None:
    """Vorhandene, vollständig lesbare Arbeitskopie (abgebrochene Downloads liegen als .part daneben)."""
    p = proxy_path(project)
    if not p.exists() or p.suffix == ".part":
        return None
    try:
        info = probe(p)
    except ClipError:
        return None
    if not info.get("has_video"):
        return None
    if project.duration and info["duration"] < project.duration * 0.97 - 2:
        return None
    return p


# ---------------------------------------------------------------------------------------------- ingest
def ingest(ctx: JobContext) -> dict:
    project = _load_project(ctx.project_id)
    pdir = project_dir(project.id)
    check_disk(pdir)
    _save_project(project.id, status="ingesting", error=None)
    try:
        ref = parse_source(project.url)
        meta = dict(project.meta)
        existing = _valid_proxy(project)
        if existing:
            # Checkpoint: Arbeitskopie ist schon vollständig da (Fortsetzen nach Abbruch/Neustart)
            ctx.progress(0.8, "Arbeitskopie vorhanden")
            meta["proxy_path"] = str(existing)
            project = _save_project(project.id, meta=meta)
        elif ref.platform == "local":
            ctx.progress(0.02, "Datei wird gelesen")
            info = probe(ref.url)
            if not info["has_video"]:
                raise ClipError(ErrorCode.INVALID_URL, "Die Datei enthält keine Videospur.")
            browser_ok = info["vcodec"] == "h264" and info["acodec"] in ("aac", "mp3", None) \
                and Path(ref.url).suffix.lower() in (".mp4", ".m4v", ".mov")
            if browser_ok and info["height"] <= 1080:
                meta["proxy_path"] = ref.url
            else:
                h = get_settings().proxy_height
                run_ffmpeg(["-i", ref.url, "-vf", f"scale=-2:'min({h},ih)'", "-c:v", "libx264", "-preset", "veryfast",
                            "-crf", "26", "-g", "48", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
                            str(pdir / "proxy.mp4")], duration=info["duration"], ctx=ctx,
                           on_progress=ctx.sub(0.05, 0.8, "Arbeitskopie wird erstellt"),
                           error_code=ErrorCode.DOWNLOAD_FAILED, error_msg="Arbeitskopie konnte nicht erstellt werden.")
                meta["proxy_path"] = str(pdir / "proxy.mp4")
            project = _save_project(project.id, title=project.title or Path(ref.url).stem, duration=info["duration"],
                                    width=info["width"], height=info["height"], fps=info["fps"], meta=meta)
        else:
            ctx.progress(0.02, "Metadaten werden geladen")
            info = ytdlp.extract_info(ref)
            summ = ytdlp.summarize(info)
            meta.update({"chapters": summ["chapters"], "heatmap": summ["heatmap"], "max_height": summ["max_height"],
                         "is_live": summ["is_live"], "start_hint": ref.start_hint})
            (pdir / "info.json").write_text(json.dumps({k: info.get(k) for k in (
                "id", "title", "uploader", "channel", "duration", "upload_date", "webpage_url", "chapters",
                "heatmap", "description")}, ensure_ascii=False, indent=1), encoding="utf-8")
            project = _save_project(project.id, title=summ["title"], channel=summ["channel"],
                                    duration=summ["duration"], thumbnail=summ["thumbnail"], source_id=ref.id,
                                    width=summ["width"], height=summ["height"], fps=summ["fps"], meta=meta,
                                    kind="live" if summ["is_live"] else project.kind)
            if summ["is_live"]:
                raise ClipError(ErrorCode.CONFLICT, "Das ist ein laufender Livestream.",
                                "Für Livestreams den Bereich 'Live' verwenden (Puffer + 'Letzte X Sekunden clippen').")
            proxy = ytdlp.download_proxy(ref, pdir, on_progress=ctx.sub(0.05, 0.8, "Arbeitskopie wird geladen"),
                                         check_cancel=ctx.check_cancel)
            if proxy.name != "proxy.mp4":
                proxy = proxy.replace(pdir / "proxy.mp4") if proxy.suffix == ".mp4" else proxy
            meta["proxy_path"] = str(proxy)
            pinfo = probe(proxy)
            project = _save_project(project.id, meta=meta, duration=project.duration or pinfo["duration"])

        if not (pdir / "audio.json").exists():
            ctx.progress(0.8, "Waveform wird berechnet")
            audio = analyze_audio(proxy_path(project), project.duration, on_progress=ctx.sub(0.8, 0.99),
                                  check_cancel=ctx.check_cancel)
            (pdir / "audio.json").write_text(json.dumps(audio), encoding="utf-8")
        clean_meta = {k: v for k, v in project.meta.items() if k != "source_removed_at"}
        _save_project(project.id, status="ready", has_proxy=True, error=None, meta=clean_meta)
    except ClipError as e:
        if e.code != ErrorCode.CANCELLED:
            _save_project(ctx.project_id, status="error", error=e.to_dict())
        raise
    except Exception as e:
        if type(e).__name__ != "Cancelled":
            _save_project(ctx.project_id, status="error",
                          error=ClipError(ErrorCode.INTERNAL, f"Import fehlgeschlagen: {e}").to_dict())
        else:
            _save_project(ctx.project_id, status="error",
                          error=ClipError(ErrorCode.CANCELLED, "Import abgebrochen.").to_dict())
        raise
    if ctx.payload.get("auto_analyze", True) and not project.has_analysis:
        ctx.submit("analyze", ctx.payload.get("analyze_options") or {})
    elif project.has_analysis:
        _save_project(project.id, status="analyzed")
    return {"duration": project.duration}


# --------------------------------------------------------------------------------------------- analyze
def analyze(ctx: JobContext) -> dict:
    project = _load_project(ctx.project_id)
    if not project.has_proxy:
        raise ClipError(ErrorCode.CONFLICT, "Projekt ist noch nicht importiert.")
    opts = ctx.payload
    pdir = project_dir(project.id)
    src = proxy_path(project)
    dur = project.duration or probe(src)["duration"]
    n = int(np.ceil(dur))
    _save_project(project.id, status="analyzing")
    try:
        audio = json.loads((pdir / "audio.json").read_text(encoding="utf-8"))
        signals: dict[str, np.ndarray] = {"loudness": sig.loudness_signal(audio["loudness"], n)}
        if project.meta.get("heatmap"):
            signals["heatmap"] = sig.heatmap_signal(project.meta["heatmap"], n)

        segments: list[dict] = []
        tfile = pdir / "transcript.json"
        if opts.get("transcribe", True):
            prev = json.loads(tfile.read_text(encoding="utf-8")) if tfile.exists() else None
            # Schnelles GPU-Transkript neu machen, wenn inzwischen „Genau“ (CPU/CUDA) eingestellt ist
            upgrade = bool(prev and prev.get("device") == "vulkan" and pick_model()[1] != "vulkan")
            if prev and not opts.get("force") and not upgrade:
                segments = prev["segments"]
            else:
                part = pdir / "transcript.partial.json"
                stage = "Transkription wird fortgesetzt" if part.exists() else "Transkription (Whisper)"
                res = transcribe(src, dur, on_progress=ctx.sub(0.02, 0.6, stage), check_cancel=ctx.check_cancel,
                                 partial=part, language=vocab.language_for(project.channel) or None)
                tfile.write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
                segments = res["segments"]
            _save_project(project.id, has_transcript=True)
            signals["transcript"] = sig.transcript_signal(segments, n)

        if project.platform == "twitch" and project.kind == "vod" and opts.get("chat", True):
            ctx.progress(0.6, "Twitch-Chat wird geladen")
            chat_file = pdir / "chat.json"
            if not chat_file.exists():
                download_chat(project.source_id, chat_file)
            if chat_file.exists():
                signals["chat"] = sig.chat_signal(load_messages(chat_file), n)

        events: dict[str, list[float]] | None = None
        efile = pdir / "audio_events.json"
        if get_settings().audio_events and opts.get("audio_events", True):
            if efile.exists() and not opts.get("force"):
                events = json.loads(efile.read_text(encoding="utf-8"))
            else:
                ctx.progress(0.61, "Lachen, Schreie und Jubel werden erkannt")
                try:
                    events = detect_events(src, dur, on_progress=ctx.sub(0.61, 0.65), check_cancel=ctx.check_cancel,
                                           on_stage=lambda st: ctx.progress(None, st))
                    efile.write_text(json.dumps(events), encoding="utf-8")
                except Exception as e:  # Zusatzsignal: ohne Netz/Modell läuft die Analyse normal weiter
                    if type(e).__name__ == "Cancelled" or (isinstance(e, ClipError) and e.code == ErrorCode.CANCELLED):
                        raise
                    log.warning("Geräuscherkennung übersprungen: %s", e)
            if events:
                signals["reaction"] = sig.reaction_signal(events, n)

        scenes: list[float] = []
        if opts.get("scenes", True):
            sfile = pdir / "scenes.json"  # Checkpoint: Szenenerkennung ist bei langen VODs teuer
            if sfile.exists() and not opts.get("force"):
                scenes = json.loads(sfile.read_text(encoding="utf-8"))
                ctx.progress(0.92, "Szenenschnitte aus Zwischenstand")
            else:
                scenes = detect_scenes(src, dur, on_progress=ctx.sub(0.65, 0.92, "Szenenschnitte werden erkannt"),
                                       check_cancel=ctx.check_cancel)
                sfile.write_text(json.dumps(scenes), encoding="utf-8")

        ctx.progress(0.93, "Highlights werden bewertet")
        highlights, score = find_highlights(
            signals, dur, target_len=float(opts.get("target_len", 30)), min_len=float(opts.get("min_len", 12)),
            max_len=float(opts.get("max_len", 75)), count=int(opts.get("count", 10)), weights=opts.get("weights"),
            sentence_starts=[s["start"] for s in segments], sentence_ends=[s["end"] for s in segments],
            scene_cuts=scenes, segments=segments)
        ai_note = ""
        if opts.get("whole_clip"):  # fertiger Twitch-Clip: ganz übernehmen statt darin nach Stellen zu suchen
            end = min(dur, probe(src)["duration"] or dur)
            highlights = [Highlight(start=0.0, end=end, peak=float(np.argmax(score)) if len(score) else 0.0,
                                    score=float(np.mean(score)) if len(score) else 0.0, title=project.title)]
        elif segments and ai_select.enabled():
            ctx.progress(0.94, "Claude wählt Stellen nach Inhalt")
            count = int(opts.get("count", 10))
            try:
                picks = ai_select.select(segments, score, dur, events, title=project.title or "", count=count,
                                         min_len=float(opts.get("min_len", 12)), max_len=float(opts.get("max_len", 75)))
                highlights = ai_select.merge(picks, highlights, count)
            except Exception as e:  # noqa: BLE001 – Netz, Auth, Limit: gemessene Highlights behalten
                log.warning("KI-Auswahl fehlgeschlagen: %s", e)
                ai_note = f"KI-Auswahl nicht verfügbar ({type(e).__name__}), nur Messwerte verwendet. API-Schlüssel und Internet prüfen."
        analysis = {
            "score": [round(float(x), 3) for x in score],
            "signals": {k: [round(float(x), 3) for x in v] for k, v in signals.items()},
            "scenes": scenes,
            "ai_note": ai_note,
            "highlights": [h.__dict__ for h in highlights],
            "chapters": project.meta.get("chapters") or [],
            "created_at": datetime.now(UTC).isoformat(),
        }
        (pdir / "analysis.json").write_text(json.dumps(analysis), encoding="utf-8")

        with session_scope() as s:
            exported = {e.clip_id for e in s.exec(select(Export).where(Export.project_id == project.id)).all()}
            held = [(c.start, c.end) for c in s.exec(select(Clip).where(Clip.project_id == project.id)).all() if c.waiting]
            for c in s.exec(select(Clip).where(Clip.project_id == project.id, Clip.origin == "auto")).all():
                if c.id not in exported and not c.waiting:
                    s.delete(c)
            for i, h in enumerate(highlights, 1):
                if any(abs(a - h.start) < 0.5 and abs(b - h.end) < 0.5 for a, b in held):
                    continue  # wartet schon auf Freigabe, mit den Einstellungen des Nutzers
                s.add(Clip(project_id=project.id, title=h.title or f"Highlight {i}", start=h.start, end=h.end,
                           origin="auto", score=h.score, reasons=h.reasons))
            s.flush()
            # Alle Clips (auch manuelle) mit den neuen Signalen nach Viralität bewerten
            vsig = ProjectSignals(pdir)
            for c in s.exec(select(Clip).where(Clip.project_id == project.id)).all():
                r = vsig.score(c.start, c.end)
                c.virality, c.virality_info = r["score"], r
                s.add(c)
                for e in s.exec(select(Export).where(Export.clip_id == c.id)).all():
                    if e.settings.get("range") == [c.start, c.end]:
                        e.virality, e.virality_info = c.virality, c.virality_info
                        s.add(e)
            s.commit()
            pending = [(c.id, c.start, c.end, c.title, c.virality_info)
                       for c in s.exec(select(Clip).where(Clip.project_id == project.id)).all() if not c.post]
        # Upload-Texte (Titel, Beschreibung, Hashtags) für neue Clips
        pdict = project.model_dump(mode="json")
        for i, (cid, start, end, title, vinfo) in enumerate(pending):
            ctx.progress(0.95 + 0.05 * i / max(1, len(pending)), "Titel und Hashtags werden geschrieben")
            ctx.check_cancel()
            post = generate_post(pdict, {"start": start, "end": end, "title": title}, segments or None, vinfo)
            with session_scope() as s:
                c = s.get(Clip, cid)
                if c:
                    c.post = post
                    s.add(c)
                    s.commit()
        _save_project(project.id, status="analyzed", has_analysis=True)
        if opts.get("auto_export"):
            ctx.progress(0.99, "Beste Clips werden exportiert")
            auto_export(ctx, project.id, opts["auto_export"])
    except BaseException:
        _save_project(project.id, status="ready")
        raise
    return {"highlights": len(highlights)}


def auto_export(ctx: JobContext, project_id: str, cfg: dict) -> list[str]:
    """Die viralsten Clips (≥ min_virality, höchstens top_n) mit den gespeicherten Einstellungen rendern."""
    from ..api.schemas import ExportRequest
    from ..live import waiting

    req = ExportRequest.model_validate(cfg.get("settings") or {})
    if req.layout == "split" and not req.facecam:
        req = req.model_copy(update={"layout": "track"})
    ids = []
    with session_scope() as s:
        clips = s.exec(select(Clip).where(Clip.project_id == project_id)
                       .order_by(col(Clip.virality).desc())).all()
        chosen = [c for c in clips if c.virality >= float(cfg.get("min_virality", 0))][: int(cfg.get("top_n", 3))]
        if cfg.get("review"):  # erst Einstellungen ansehen: Clip nur vormerken
            for c in chosen:
                if not c.waiting:
                    waiting.hold(s, c, req.model_dump(mode="json"))
            s.commit()
            return []
        for c in chosen:
            settings = req.model_dump(mode="json")
            settings["quality"] = req.quality or get_settings().quality
            settings["range"] = [c.start, c.end]
            title = (c.post or {}).get("title") or c.title
            ex = Export(clip_id=c.id, project_id=project_id, title=title, aspect=req.aspect, settings=settings,
                        virality=c.virality, virality_info=c.virality_info)
            s.add(ex)
            s.commit()
            s.refresh(ex)
            ex.job_id = ctx.submit("render", {}, ref_id=ex.id)
            s.add(ex)
            s.commit()
            ids.append(ex.id)
    return ids


# ---------------------------------------------------------------------------------------------- render
def render(ctx: JobContext) -> dict:
    with session_scope() as s:
        export = s.get(Export, ctx.ref_id)
        if not export:
            raise ClipError(ErrorCode.NOT_FOUND, "Export nicht gefunden.")
        clip = s.get(Clip, export.clip_id)
        project = s.get(Project, export.project_id)
        if not clip or not project:
            raise ClipError(ErrorCode.NOT_FOUND, "Clip oder Projekt wurde gelöscht.")
        export.status = "running"
        s.add(export)
        s.commit()
    try:
        result = render_export(ctx, project, clip, export)
    except BaseException as e:
        with session_scope() as s:
            ex = s.get(Export, ctx.ref_id)
            if ex:
                ex.status = "cancelled" if type(e).__name__ == "Cancelled" else "error"
                ex.error = e.to_dict() if isinstance(e, ClipError) else {"code": "INTERNAL", "message": str(e)}
                s.add(ex)
                s.commit()
        raise
    with session_scope() as s:
        ex = s.get(Export, ctx.ref_id)
        assert ex
        for k in ("path", "thumb_path", "width", "height", "duration", "size_bytes"):
            setattr(ex, k, result[k])
        ex.srt_path = export.srt_path
        ex.status = "done"
        ex.settings = {**ex.settings, "encoder": result["encoder"], "source_height": result["source_height"],
                       **{k: result[k] for k in ("fps", "loudness_pass", "sharpen", "tonemapped")}}
        s.add(ex)
        s.commit()
    drafts.enqueue(ctx.ref_id)
    return result


# ---------------------------------------------------------------------------------------------- captions
def captions(ctx: JobContext) -> dict:
    """Genauen Untertitel-Text eines Clips zum Prüfen/Bearbeiten im Editor erzeugen."""
    with session_scope() as s:
        clip = s.get(Clip, ctx.ref_id)
        project = s.get(Project, clip.project_id) if clip else None
        if not clip or not project:
            raise ClipError(ErrorCode.NOT_FOUND, "Clip oder Projekt wurde gelöscht.")
    data = prepare_captions(project, clip, ctx)
    return {"clip_id": clip.id, "words": sum(len(x["words"]) for x in data["segments"])}


def register_all(manager: JobManager) -> None:
    s = get_settings()
    manager.register("ingest", ingest, limit=s.max_parallel_downloads)
    manager.register("analyze", analyze, limit=1)
    manager.register("render", render, limit=s.max_parallel_renders)
    manager.register("captions", captions, limit=1)
