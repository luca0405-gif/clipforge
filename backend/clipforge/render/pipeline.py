"""Render eines Clips: Quelle (lokal oder Stream-URL) → Layout → Glas/Untertitel → Encode → Vorschaubild."""
from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..analysis import vocab
from ..analysis.faces import track_faces
from ..analysis.transcript import detect_language, transcribe
from ..core.config import get_settings
from ..core.errors import ClipError, ErrorCode
from ..core.paths import export_dir, fonts_dir, project_dir
from ..sources.media import check_disk, probe, run_ffmpeg
from ..sources.url_parser import parse_source
from ..sources.ytdlp import resolve_streams
from ..system.binaries import NO_WINDOW, available_filters, ffmpeg_path, ffprobe_path, pick_encoder
from . import builder
from .captions import below_picture, build_ass, build_headline, build_srt, glass_box, group_words, resolve_style

if TYPE_CHECKING:
    from ..db.models import Clip, Export, Project
    from ..jobs.manager import JobContext

log = logging.getLogger("clipforge.render")
PRECISE_MODEL = "large-v3"  # genaueste Whisper-Stufe für die Untertitel beim Export
# Sekunden ohne Fortschritt, nach denen ein hängendes ffmpeg beendet und neu gestartet wird
STALL_TIMEOUT = 30.0
STALL_RETRIES = 4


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
                            "local": True}], "width": info["width"], "height": info["height"], "fps": info["fps"],
                "hdr": info.get("color_transfer") in builder.HDR_TRANSFERS, "hdr_transfer": info.get("color_transfer"),
                "bt601": info.get("color_space") in ("bt470bg", "smpte170m")}
    ref = parse_source(project.url)
    res = resolve_streams(ref, get_settings().export_max_height)
    if not res.get("width") or not res.get("height"):
        res["width"], res["height"] = _source_size(project, res)
    return res


def _source_size(project: Project, res: dict) -> tuple[int, int]:
    """Bildgröße, wenn yt-dlp sie nicht kennt (Twitch-Clips: nur die Höhe). Eine falsche Breite verschiebt den Ausschnitt."""
    inp = next((i for i in res["inputs"] if i.get("has_video")), None)
    if inp:
        args = [ffprobe_path(), "-v", "error"]
        if not inp.get("local") and inp.get("headers"):
            args += ["-headers", "".join(f"{k}: {v}\r\n" for k, v in inp["headers"].items())]
        args += ["-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", inp["url"]]
        try:
            out = subprocess.run(args, capture_output=True, text=True, timeout=60, creationflags=NO_WINDOW).stdout
            w, h = (int(x) for x in out.strip().splitlines()[0].split("x")[:2])
            if w > 0 and h > 0:
                return w, h
        except (subprocess.TimeoutExpired, OSError, ValueError, IndexError):
            log.warning("Größe der Quelle nicht lesbar, nutze das Seitenverhältnis der Vorschau")
    height = res.get("height") or project.height or 1080
    if project.width and project.height:
        return round(project.width / project.height * height), height
    try:
        info = probe(project_dir(project.id) / "proxy.mp4")
        return round(info["width"] / info["height"] * height / 2) * 2, height
    except (ClipError, OSError, ZeroDivisionError):
        return round(height * 16 / 9), height


def _measure_loudness(inp: dict, start: float, duration: float, ctx: JobContext) -> dict | None:
    """loudnorm Pass 1 nur über den Clipbereich (nur Audio, schnell). None bei Stille oder Fehler."""
    args = [ffmpeg_path(), "-hide_banner", "-nostdin", "-nostats", "-loglevel", "info"]
    if not inp.get("local"):
        args += _http_args(inp.get("headers") or {})
    args += ["-ss", f"{start:.3f}", "-i", inp["url"], "-t", f"{duration:.3f}", "-vn", "-sn",
             "-af", f"loudnorm={builder.LOUDNESS}:print_format=json", "-f", "null", "-"]
    ctx.check_cancel()
    try:
        proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                                encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
        ctx.track(proc)
        _, err = proc.communicate(timeout=max(120, duration * 4))
    except subprocess.TimeoutExpired:
        proc.kill()
        return None
    ctx.check_cancel()
    i = err.rfind("{")
    if proc.returncode != 0 or i < 0:
        return None
    try:
        m = json.loads(err[i: err.rfind("}") + 1])
        if float(m["input_i"]) < -70:  # (fast) stiller Clip: nichts zu normalisieren
            return None
        return m
    except (ValueError, KeyError):
        return None


def captions_file(project_id: str, clip_id: str) -> Path:
    """Geprüfter/bearbeiteter Untertitel-Text eines Clips (Editor → „Untertitel-Text“)."""
    return project_dir(project_id) / "captions" / f"{clip_id}.json"


def saved_captions(project_id: str, clip: Clip) -> dict | None:
    """Gespeicherter Untertitel-Text, sofern er den aktuellen Clipbereich abdeckt."""
    f = captions_file(project_id, clip.id)
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if data.get("start", 1e9) <= clip.start + 0.05 and data.get("end", -1) >= clip.end - 0.05:
        return data
    return None


def _max_word_dur(word: str) -> float:
    return 0.6 + 0.09 * len(word.strip())


def cap_word_times(segments: list[dict]) -> list[dict]:
    """Überlange Wörter kürzen: Whisper hängt Pausen, Musik oder Rufe gern an ein Wort (z. B. „bin“ 7 s lang)."""
    for seg in segments:
        words = seg.get("words") or []
        for w in words:
            w["end"] = round(min(w["end"], w["start"] + _max_word_dur(w["word"])), 3)
        if words:
            seg["end"] = max(w["end"] for w in words)
    return segments


def drop_ellipses(segments: list[dict]) -> list[dict]:
    """Auslassungspunkte entfernen, die Whisper bei Pausen setzt („...Potatoes...“)."""
    out = []
    for seg in segments:
        words = [{**w, "word": re.sub(r"^(\s*)(?:\.{2,}|…)+|(?:\.{2,}|…)+$", r"\1", w["word"])} for w in seg.get("words") or []]
        words = [w for w in words if w["word"].strip()]
        if words:
            out.append({**seg, "words": words, "text": "".join(w["word"] for w in words).strip()})
    return out


def _split_words(words: list[dict]) -> list[dict]:
    """Ein Feld mit Leerzeichen („ich bin“) wird zu mehreren Wörtern; die Zeit wird nach Länge aufgeteilt."""
    out = []
    for w in words:
        parts = str(w.get("word", "")).split()
        if len(parts) <= 1:
            out.append(w)
            continue
        total = sum(len(p) for p in parts)
        t = w["start"]
        for p in parts:
            d = (w["end"] - w["start"]) * len(p) / total
            out.append({**w, "start": round(t, 3), "end": round(t + d, 3), "word": " " + p})
            t += d
    return out


def save_captions(project_id: str, clip: Clip, segments: list[dict], edited: bool) -> dict:
    lo, hi = clip.start - 0.5, clip.end + 0.5
    segs = []
    for seg in segments:
        words = [w for w in _split_words(seg.get("words") or [])
                 if str(w.get("word", "")).strip() and w["end"] > lo and w["start"] < hi]
        if not words:
            continue
        segs.append({"start": words[0]["start"], "end": words[-1]["end"],
                     "text": "".join(w["word"] if w["word"].startswith(" ") else " " + w["word"] for w in words).strip(),
                     "words": words})
    data = {"start": clip.start, "end": clip.end, "edited": edited, "segments": segs}
    f = captions_file(project_id, clip.id)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)
    return data


def prepare_captions(project: Project, clip: Clip, ctx: JobContext) -> dict:
    """Genauen Untertitel-Text für den Clip erzeugen und zum Bearbeiten speichern."""
    ctx.progress(0.02, "Untertitel werden genau erkannt")
    segs = _clip_transcript(project, clip, ctx, 0.05, 0.95, use_saved=False)
    return save_captions(project.id, clip, segs, edited=False)


def _clip_transcript(project: Project, clip: Clip, ctx: JobContext, start_p: float, end_p: float,
                     use_saved: bool = True) -> list[dict]:
    """Untertitel-Text für den Clip.

    - Im Editor geprüfter/bearbeiteter Text: hat immer Vorrang.

    - Projekt-Transkript von faster-whisper (CPU/CUDA): direkt verwenden. Ausnahme sind fertige Twitch-Clips: Sie
      sind kurz und gehen oft ungeprüft weiter, deshalb immer mit der genauesten Stufe.
    - Projekt-Transkript von der schnellen GPU-Transkription (whisper.cpp/Vulkan): gut genug, um Highlights zu
      finden, aber bei Musik/Rufen ungenau (falscher Text, Wörter ohne Dauer). Darum nur den Clipbereich mit
      faster-whisper auf der CPU neu transkribieren (~1 s je Sekunde Clip). Scheitert das, GPU-Text verwenden.
    - Kein Transkript: Clipbereich transkribieren.
    """
    if use_saved and (saved := saved_captions(project.id, clip)):
        return saved["segments"]
    pdir = project_dir(project.id)
    tfile = pdir / "transcript.json"
    if tfile.exists():
        data = json.loads(tfile.read_text(encoding="utf-8"))
        if data.get("device") != "vulkan" and (project.kind != "clip" or data.get("model") == PRECISE_MODEL):
            return data["segments"]
        try:
            lang = vocab.language_for(project.channel) or data.get("language") or ""
            if not lang:
                # Ältere GPU-Transkripte ohne Sprache: einmal übers ganze Video bestimmen und merken
                src = pdir / "proxy.mp4" if (pdir / "proxy.mp4").exists() else Path(project.url)
                lang = detect_language(src, float(project.duration or 0) or 60.0)
                if lang:
                    data["language"] = lang
                    tfile.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            # Untertitel müssen exakt sein: für den kurzen Clip die genaueste Whisper-Stufe
            return _range_transcript(project, clip, ctx, start_p, end_p, device="cpu",
                                     language=lang or None, model=PRECISE_MODEL)
        except ClipError as e:
            log.warning("Genaue Clip-Transkription fehlgeschlagen, nutze Projekt-Transkript: %s %s", e.message, e.detail)
            return data["segments"]
    return _range_transcript(project, clip, ctx, start_p, end_p)


def _range_transcript(project: Project, clip: Clip, ctx: JobContext, start_p: float, end_p: float, *,
                      device: str | None = None, language: str | None = None,
                      model: str | None = None) -> list[dict]:
    pdir = project_dir(project.id)
    src = pdir / "proxy.mp4" if (pdir / "proxy.mp4").exists() else Path(project.url)
    wav = pdir / f"range_{clip.id}.wav"
    pad = 1.0
    s0 = max(0.0, clip.start - pad)
    run_ffmpeg(["-ss", f"{s0:.3f}", "-i", str(src), "-t", f"{clip.end - s0 + pad:.3f}", "-vn", "-ac", "1",
                "-ar", "16000", str(wav)], duration=clip.end - s0 + pad, ctx=ctx,
               error_code=ErrorCode.TRANSCRIBE_FAILED, error_msg="Audio für Untertitel konnte nicht gelesen werden.")
    try:
        length = clip.end - s0 + pad
        words = vocab.words_for(project.channel, language) if model else []
        mid_p = (start_p + end_p) / 2 if words else end_p
        res = transcribe(wav, length, on_progress=ctx.sub(start_p, mid_p), check_cancel=ctx.check_cancel,
                         device=device, language=language, model=model, precise=model is not None)
        if words and res["segments"]:
            # Zweiter Durchlauf mit den Wörtern des Streamers; übernommen werden nur verhörte Listenwörter
            try:
                boosted = transcribe(wav, length, on_progress=ctx.sub(mid_p, end_p), check_cancel=ctx.check_cancel,
                                     device=device, language=language or res.get("language"), model=model,
                                     precise=True, hotwords=", ".join(words))
                res["segments"] = vocab.fuse(res["segments"], boosted["segments"], words)
            except ClipError as e:
                log.warning("Durchlauf mit Wortliste fehlgeschlagen, nutze Text ohne: %s %s", e.message, e.detail)
    finally:
        wav.unlink(missing_ok=True)
    for seg in res["segments"]:
        seg["start"] += s0
        seg["end"] += s0
        for w in seg["words"]:
            w["start"] += s0
            w["end"] += s0
    return cap_word_times(drop_ellipses(res["segments"]))


def _checkpoint(work: Path, name: str, key: Any, fn: Callable[[], Any]) -> Any:
    """Zwischenergebnis im Export-Ordner sichern: ein fortgesetzter Render überspringt erledigte Schritte."""
    f = work / f"ckpt_{name}.json"
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        if data.get("key") == key:
            return data["value"]
    except (OSError, ValueError):
        pass
    value = fn()
    f.write_text(json.dumps({"key": key, "value": value}), encoding="utf-8")
    return value


def _content_ratio(spec: builder.LayoutSpec, sw: int, sh: int) -> float:
    r = builder.Rect.of(spec.content)
    return r.w * sw / max(1.0, r.h * sh)


def _fps_value(s: str) -> float:
    n, _, d = s.partition("/")
    return float(n) / float(d or 1)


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
    ow, oh = builder.output_size(aspect, sw, sh, uhd=str(settings.get("resolution", "")) == "2160")
    if aspect == "16:9" and settings.get("layout") in (None, "crop", "track") and abs(sw / sh - 16 / 9) < 0.02:
        settings = {**settings, "layout": "fit"}
    spec = builder.describe(settings)

    # Gesichtsverfolgung (auf dem Proxy, normierte Koordinaten gelten auch für die Vollauflösung)
    if spec.layout == "track":
        pdir = project_dir(project.id)
        tsrc = pdir / "proxy.mp4" if (pdir / "proxy.mp4").exists() else Path(project.url)
        pinfo = probe(tsrc)
        tr = _checkpoint(work, "track", [clip.start, clip.end, 2], lambda: track_faces(
                         tsrc, clip.start, clip.end, pinfo["width"], pinfo["height"],
                         on_progress=ctx.sub(0.04, 0.15, "Gesichter werden verfolgt"), check_cancel=ctx.check_cancel))
        spec.track = tr["keyframes"]
        spec.fps = float(src.get("fps") or 30)

    # Untertitel
    style = resolve_style(settings)
    groups: list[dict] = []
    if style:
        ctx.progress(0.15, "Untertitel werden vorbereitet")
        cap = captions_file(project.id, clip.id)
        segments = _checkpoint(work, "transcript", [clip.start, clip.end, 3, cap.stat().st_mtime if cap.exists() else 0],
                               lambda: _clip_transcript(project, clip, ctx, 0.15, 0.3))
        groups = group_words(segments, clip.start, clip.end, style)
        if spec.layout in ("blur", "fit") and (settings.get("caption_opts") or {}).get("position") is None:
            style = below_picture(style, groups, ow, oh, _content_ratio(spec, sw, sh))
        if groups:
            gbox = glass_box(groups, style, ow, oh)
            (work / "captions.ass").write_text(
                build_ass(groups, style, ow, oh, settings.get("glass_mode", "dark"), gbox,
                          settings.get("word_anim", "auto")), encoding="utf-8")
            srt = work / "captions.srt"
            srt.write_text(build_srt(groups), encoding="utf-8")
            export.srt_path = str(srt)
    headline = str(settings.get("headline") or "").strip()
    if headline:
        top = (oh - min(oh, ow / _content_ratio(spec, sw, sh))) / 2 if spec.layout in ("blur", "fit") else None
        (work / "headline.ass").write_text(build_headline(headline, ow, oh, top), encoding="utf-8")
    fonts = work / "fonts"
    if (style or headline) and not fonts.exists():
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
    filters = available_filters()
    vin = f"[{v_idx}:v]"
    if src.get("hdr"):
        if "zscale" not in filters:
            raise ClipError(ErrorCode.RENDER_FAILED, "Die Quelle ist HDR, dein ffmpeg kann aber kein Tonemapping (zscale).",
                            "Einen ffmpeg-Build mit libzimg installieren, z. B. winget install Gyan.FFmpeg.")
        graph.append(builder.tonemap_chain(vin, "[v_sdr]", src.get("hdr_transfer") or "smpte2084"))
        vin = "[v_sdr]"
    vchain, cmds = builder.video_chain(spec, sw, sh, ow, oh, vin, "[v_lay0]")
    if cmds:
        (work / "track.cmd").write_text(cmds, encoding="utf-8")
    graph.append(vchain)
    # Hochskalierte Inhalte (z. B. 1080p-Ausschnitt → 1080×1920) dezent nachschärfen, vor Glas und Schrift
    sharpen = builder.sharpen_filter(builder.upscale_factor(spec, sw, sh, ow, oh)) if "cas" in filters else None
    if settings.get("sharpen", True) is False:
        sharpen = None
    graph.append(f"[v_lay0]{sharpen or 'null'}[v_lay]")
    last = "[v_lay]"
    box = glass_box(groups, style, ow, oh) if style else None
    if box:
        meta = builder.make_glass_assets(box, work, settings.get("glass_mode", "dark"))
        args += ["-loop", "1", "-i", "glass_mask.png", "-loop", "1", "-i", "glass_rim.png",
                 "-loop", "1", "-i", "glass_shadow.png"]
        graph.append(builder.glass_chain(box, meta["pad"], last, "[v_gl]", f"[{n_inputs}:v]", f"[{n_inputs + 1}:v]",
                                         f"[{n_inputs + 2}:v]", settings.get("glass_mode", "dark")))
        last = "[v_gl]"
    fps = float(src.get("fps") or 30)
    out_fps = builder.output_fps(fps)
    post = []
    if headline:
        post.append("subtitles=headline.ass:fontsdir=fonts")
    if groups:
        post.append("subtitles=captions.ass:fontsdir=fonts")
    post.append(f"fps={out_fps}")  # konstante Bildrate (Twitch-VODs sind teils variabel)
    if src.get("bt601"):
        post.append("scale=in_color_matrix=bt601:out_color_matrix=bt709:out_range=tv")
    post.append("format=yuv420p")
    graph.append(f"{last}{','.join(post)}[vout]")
    if a_idx is not None:
        normalize = bool(settings.get("normalize", True))
        measured = None
        if normalize:
            ctx.progress(0.28, "Lautheit wird gemessen")
            measured = _checkpoint(work, "loudness", [clip.start, duration],
                                   lambda: _measure_loudness(src["inputs"][a_idx], clip.start, duration, ctx))
        graph.append(builder.audio_chain(f"[{a_idx}:a]", "[aout]", duration, normalize, measured,
                                         soxr="soxr" in filters, volume=float(settings.get("volume", 1.0))))

    quality = settings.get("quality") or s.quality
    encoder = pick_encoder(settings.get("encoder_mode", "auto"))
    out = work / "clip.mp4"
    args += ["-filter_complex", ";".join(graph), "-map", "[vout]"]
    if a_idx is not None:
        args += ["-map", "[aout]"]
    args += ["-t", f"{duration:.3f}", *builder.encoder_args(quality, encoder, _fps_value(out_fps)), "-metadata", f"title={export.title}",
             "out.tmp.mp4"]
    (work / "ffmpeg_args.json").write_text(json.dumps(args, indent=1), encoding="utf-8")
    done_key = json.dumps(args, sort_keys=True)
    marker = work / "ckpt_render.txt"
    if ctx.attempt and out.exists() and marker.exists() and marker.read_text(encoding="utf-8") == done_key:
        ctx.progress(0.95, "Video war schon fertig gerendert")
    else:
        ctx.progress(0.3, f"Rendering {ow}×{oh} ({encoder})")
        for attempt in range(STALL_RETRIES + 1):  # Watchdog: hängendes ffmpeg beenden und neu starten
            try:
                run_ffmpeg(args, duration=duration, ctx=ctx, on_progress=ctx.sub(0.3, 0.97), cwd=work,
                           error_msg="Rendering fehlgeschlagen.", stall_timeout=STALL_TIMEOUT)
                break
            except ClipError as e:
                if e.code != ErrorCode.RENDER_STALLED or attempt == STALL_RETRIES:
                    raise
                log.warning("Render %s hing, Neustart %d/%d", export.id, attempt + 1, STALL_RETRIES)
                ctx.progress(0.3, f"Rendering hing – Neustart {attempt + 1}/{STALL_RETRIES}")
        (work / "out.tmp.mp4").replace(out)
        marker.write_text(done_key, encoding="utf-8")

    ctx.progress(0.97, "Vorschaubild")
    thumb = work / "thumb.jpg"
    subprocess.run([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{min(duration / 3, 3):.2f}",
                    "-i", str(out), "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "3", str(thumb)],
                   capture_output=True, creationflags=NO_WINDOW)
    info = probe(out)
    return {"path": str(out), "thumb_path": str(thumb) if thumb.exists() else "", "width": info["width"],
            "height": info["height"], "duration": info["duration"], "size_bytes": out.stat().st_size,
            "encoder": encoder, "source_height": sh, "quality": quality, "fps": info["fps"],
            "loudness_pass": "2-pass" if (a_idx is not None and measured) else "1-pass" if a_idx is not None else "",
            "sharpen": sharpen or "", "tonemapped": bool(src.get("hdr"))}
