"""Render eines Clips: Quelle (lokal oder Stream-URL) → Layout → Glas/Untertitel → Encode → Vorschaubild."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..analysis.faces import track_faces
from ..analysis.transcript import transcribe
from ..core.config import get_settings
from ..core.errors import ClipError, ErrorCode
from ..core.paths import export_dir, fonts_dir, project_dir
from ..sources.media import check_disk, probe, run_ffmpeg
from ..sources.url_parser import parse_source
from ..sources.ytdlp import resolve_streams
from ..system.binaries import NO_WINDOW, ffmpeg_path, pick_encoder
from . import builder
from .captions import STYLES, build_ass, build_srt, glass_box, group_words

if TYPE_CHECKING:
    from ..db.models import Clip, Export, Project
    from ..jobs.manager import JobContext


def _http_args(headers: dict) -> list[str]:
    args = ["-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_on_network_error", "1",
            "-reconnect_delay_max", "10", "-rw_timeout", "30000000"]
    if headers:
        args += ["-headers", "".join(f"{k}: {v}\r\n" for k, v in headers.items())]
    return args


def resolve_inputs(project: Project) -> dict:
    if project.platform == "local":
        info = probe(project.url)
        return {"inputs": [{"url": project.url, "headers": {}, "has_video": True, "has_audio": info["has_audio"],
                            "local": True}], "width": info["width"], "height": info["height"], "fps": info["fps"]}
    ref = parse_source(project.url)
    res = resolve_streams(ref, get_settings().export_max_height)
    if not res.get("width") or not res.get("height"):
        res["width"], res["height"] = project.width or 1920, project.height or 1080
    return res


def _clip_transcript(project: Project, clip: Clip, ctx: JobContext, start_p: float, end_p: float) -> list[dict]:
    """Projekt-Transkript verwenden; fehlt es, nur den Clipbereich transkribieren."""
    pdir = project_dir(project.id)
    tfile = pdir / "transcript.json"
    if tfile.exists():
        return json.loads(tfile.read_text(encoding="utf-8"))["segments"]
    src = pdir / "proxy.mp4" if (pdir / "proxy.mp4").exists() else Path(project.url)
    wav = pdir / f"range_{clip.id}.wav"
    pad = 1.0
    s0 = max(0.0, clip.start - pad)
    run_ffmpeg(["-ss", f"{s0:.3f}", "-i", str(src), "-t", f"{clip.end - s0 + pad:.3f}", "-vn", "-ac", "1",
                "-ar", "16000", str(wav)], duration=clip.end - s0 + pad, ctx=ctx,
               error_code=ErrorCode.TRANSCRIBE_FAILED, error_msg="Audio für Untertitel konnte nicht gelesen werden.")
    try:
        res = transcribe(wav, clip.end - s0 + pad, on_progress=ctx.sub(start_p, end_p), check_cancel=ctx.check_cancel)
    finally:
        wav.unlink(missing_ok=True)
    for seg in res["segments"]:
        seg["start"] += s0
        seg["end"] += s0
        for w in seg["words"]:
            w["start"] += s0
            w["end"] += s0
    return res["segments"]


def render_export(ctx: JobContext, project: Project, clip: Clip, export: Export) -> dict[str, Any]:
    settings: dict[str, Any] = export.settings
    s = get_settings()
    duration = clip.end - clip.start
    if duration <= 0.2:
        raise ClipError(ErrorCode.INVALID_RANGE, "Der Clip ist zu kurz.")
    work = export_dir(export.id)
    check_disk(work)

    ctx.progress(0.02, "Quelle wird aufgelöst")
    src = resolve_inputs(project)
    sw, sh = int(src["width"]), int(src["height"])
    aspect = settings.get("aspect", "9:16")
    ow, oh = builder.output_size(aspect, sw, sh)
    if aspect == "16:9" and settings.get("layout") in (None, "crop", "track") and abs(sw / sh - 16 / 9) < 0.02:
        settings = {**settings, "layout": "fit"}
    spec = builder.describe(settings)

    # Gesichtsverfolgung (auf dem Proxy, normierte Koordinaten gelten auch für die Vollauflösung)
    if spec.layout == "track":
        pdir = project_dir(project.id)
        tsrc = pdir / "proxy.mp4" if (pdir / "proxy.mp4").exists() else Path(project.url)
        pinfo = probe(tsrc)
        tr = track_faces(tsrc, clip.start, clip.end, pinfo["width"], pinfo["height"],
                         on_progress=ctx.sub(0.04, 0.15, "Gesichter werden verfolgt"), check_cancel=ctx.check_cancel)
        spec.track = tr["keyframes"]

    # Untertitel
    cap_id = settings.get("captions")
    style = STYLES.get(cap_id) if cap_id and cap_id != "none" else None
    groups: list[dict] = []
    if style:
        ctx.progress(0.15, "Untertitel werden vorbereitet")
        segments = _clip_transcript(project, clip, ctx, 0.15, 0.3)
        groups = group_words(segments, clip.start, clip.end, style)
        if groups:
            gbox = glass_box(groups, style, ow, oh)
            (work / "captions.ass").write_text(
                build_ass(groups, style, ow, oh, settings.get("glass_mode", "dark"), gbox), encoding="utf-8")
            srt = work / "captions.srt"
            srt.write_text(build_srt(groups), encoding="utf-8")
            export.srt_path = str(srt)
        fonts = work / "fonts"
        if not fonts.exists():
            shutil.copytree(fonts_dir(), fonts, ignore=shutil.ignore_patterns("*.txt"))

    # ffmpeg-Eingaben
    args: list[str] = []
    v_idx = a_idx = None
    for i, inp in enumerate(src["inputs"]):
        if not inp.get("local"):
            args += _http_args(inp.get("headers") or {})
        args += ["-ss", f"{clip.start:.3f}", "-i", inp["url"]]
        if inp["has_video"] and v_idx is None:
            v_idx = i
        if inp["has_audio"] and a_idx is None:
            a_idx = i
    if v_idx is None:
        raise ClipError(ErrorCode.DOWNLOAD_FAILED, "Die Quelle hat keine Videospur.")
    n_inputs = len(src["inputs"])

    graph = []
    vchain, cmds = builder.video_chain(spec, sw, sh, ow, oh, f"[{v_idx}:v]", "[v_lay]")
    if cmds:
        (work / "track.cmd").write_text(cmds, encoding="utf-8")
    graph.append(vchain)
    last = "[v_lay]"
    box = glass_box(groups, style, ow, oh) if style else None
    if box:
        meta = builder.make_glass_assets(box, work, settings.get("glass_mode", "dark"))
        args += ["-loop", "1", "-i", "glass_mask.png", "-loop", "1", "-i", "glass_rim.png",
                 "-loop", "1", "-i", "glass_shadow.png"]
        graph.append(builder.glass_chain(box, meta["pad"], last, "[v_gl]", f"[{n_inputs}:v]", f"[{n_inputs + 1}:v]",
                                         f"[{n_inputs + 2}:v]", settings.get("glass_mode", "dark")))
        last = "[v_gl]"
    fps = src.get("fps") or 30
    post = []
    if groups:
        post.append("subtitles=captions.ass:fontsdir=fonts")
    if fps > 60.5:
        post.append("fps=60")
    post.append("format=yuv420p")
    graph.append(f"{last}{','.join(post)}[vout]")
    if a_idx is not None:
        graph.append(builder.audio_chain(f"[{a_idx}:a]", "[aout]", duration, bool(settings.get("normalize", True))))

    quality = settings.get("quality") or s.quality
    encoder = pick_encoder()
    if quality == "max" and s.encoder == "auto":
        encoder = "libx264"  # bestes Ergebnis pro Bit; Hardware nur bei expliziter Wahl
    out = work / "clip.mp4"
    args += ["-filter_complex", ";".join(graph), "-map", "[vout]"]
    if a_idx is not None:
        args += ["-map", "[aout]"]
    args += ["-t", f"{duration:.3f}", *builder.encoder_args(quality, encoder), "-metadata", f"title={export.title}",
             "out.tmp.mp4"]
    (work / "ffmpeg_args.json").write_text(json.dumps(args, indent=1), encoding="utf-8")
    ctx.progress(0.3, f"Rendering {ow}×{oh} ({encoder})")
    run_ffmpeg(args, duration=duration, ctx=ctx, on_progress=ctx.sub(0.3, 0.97), cwd=work,
               error_msg="Rendering fehlgeschlagen.")
    (work / "out.tmp.mp4").replace(out)

    ctx.progress(0.97, "Vorschaubild")
    thumb = work / "thumb.jpg"
    subprocess.run([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{min(duration / 3, 3):.2f}",
                    "-i", str(out), "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "3", str(thumb)],
                   capture_output=True, creationflags=NO_WINDOW)
    info = probe(out)
    return {"path": str(out), "thumb_path": str(thumb) if thumb.exists() else "", "width": info["width"],
            "height": info["height"], "duration": info["duration"], "size_bytes": out.stat().st_size,
            "encoder": encoder, "source_height": sh, "quality": quality}
