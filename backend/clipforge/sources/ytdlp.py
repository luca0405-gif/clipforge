"""yt-dlp-Adapter: Metadaten, Proxy-Download, Stream-URLs für den verlustarmen Export, Fehler-Mapping."""
from __future__ import annotations

import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yt_dlp
from yt_dlp.utils import DownloadError, ExtractorError

from ..core.config import get_settings
from ..core.errors import ClipError, ErrorCode
from ..system.binaries import deno_path, ffmpeg_path
from .url_parser import SourceRef

log = logging.getLogger("clipforge.ytdlp")

_ERROR_PATTERNS: list[tuple[str, ErrorCode, str, str]] = [
    (r"DRM|protected by|widevine", ErrorCode.DRM_PROTECTED,
     "Das Video ist DRM-geschützt und kann nicht verarbeitet werden.", "DRM-Inhalte werden bewusst nicht unterstützt."),
    (r"available in your country|geo.?restrict|blocked it in your country|not available in your region", ErrorCode.GEO_BLOCKED,
     "Das Video ist in deiner Region gesperrt.", "Nur verfügbar, wo der Rechteinhaber es freigegeben hat."),
    (r"Sign in to confirm your age|age.?restrict|inappropriate for some users", ErrorCode.AGE_RESTRICTED,
     "Das Video ist altersbeschränkt.", "In den Einstellungen Browser-Cookies eines angemeldeten Kontos hinterlegen."),
    (r"members-only|Join this channel|subscriber.?only|subscribers-only|only available to subscribers",
     ErrorCode.SUBSCRIBER_ONLY, "Nur für Kanalmitglieder/Abonnenten verfügbar.",
     "Browser-Cookies eines berechtigten Kontos in den Einstellungen hinterlegen."),
    (r"Private video|This video is private", ErrorCode.PRIVATE_VIDEO, "Das Video ist privat.", ""),
    (r"Sign in to confirm you.re not a bot|login required|requires authentication|use --cookies",
     ErrorCode.LOGIN_REQUIRED, "Die Plattform verlangt eine Anmeldung.",
     "In den Einstellungen 'Cookies aus Browser' (z. B. firefox) oder eine cookies.txt angeben."),
    (r"will begin in|Premieres in|This live event will begin|is not currently live.*scheduled",
     ErrorCode.LIVE_NOT_STARTED, "Der Livestream hat noch nicht begonnen.", "Nach Start erneut versuchen."),
    (r"is offline|not currently live|The channel is not currently live", ErrorCode.NOT_LIVE,
     "Der Kanal ist gerade nicht live.", "Für vergangene Streams den VOD-Link (twitch.tv/videos/…) verwenden."),
    (r"Video \d+ does not exist|vod.*(expired|deleted)|HTTP Error 404", ErrorCode.VOD_EXPIRED,
     "Das Video/VOD existiert nicht mehr oder ist abgelaufen.", ""),
    (r"Video unavailable|has been removed|account.*terminated|This video is not available",
     ErrorCode.VIDEO_UNAVAILABLE, "Das Video ist nicht verfügbar.", ""),
    (r"HTTP Error 429|Too Many Requests|rate.?limit", ErrorCode.RATE_LIMITED,
     "Zu viele Anfragen – die Plattform drosselt gerade.", "Einige Minuten warten oder Cookies hinterlegen."),
    (r"JavaScript runtime|js runtime|n challenge|nsig extraction failed|Signature extraction failed",
     ErrorCode.JS_RUNTIME_MISSING, "YouTube benötigt eine JavaScript-Runtime für yt-dlp.",
     "Deno installieren: winget install DenoLand.Deno – danach ClipForge neu starten."),
    (r"Unsupported URL", ErrorCode.UNSUPPORTED_SITE, "Dieser Link wird nicht unterstützt.", ""),
    (r"CERTIFICATE_VERIFY_FAILED|certificate verify failed|SSLCertVerificationError|self.signed certificate",
     ErrorCode.CERTIFICATE_ERROR, "Die sichere Verbindung wurde abgelehnt (Zertifikat ungültig).",
     "Meist prüft ein Virenscanner (z. B. Norton, Kaspersky, Avast) HTTPS-Verbindungen. ClipForge nutzt dafür den "
     "Windows-Zertifikatsspeicher – nach „uv sync“ und einem Neustart von ClipForge sollte es gehen. Sonst in "
     "deinem Virenscanner die HTTPS-/Webschutz-Prüfung für python.exe ausnehmen."),
    (r"Unable to download|Connection|timed out|Temporary failure|getaddrinfo|Network is unreachable|proxy",
     ErrorCode.NETWORK_ERROR, "Netzwerkfehler beim Abruf.", "Internetverbindung prüfen und erneut versuchen."),
    (r"No space left", ErrorCode.DISK_FULL, "Kein Speicherplatz mehr frei.", ""),
]


def map_error(exc: BaseException) -> ClipError:
    msg = str(exc)
    for pattern, code, text, hint in _ERROR_PATTERNS:
        if re.search(pattern, msg, re.IGNORECASE):
            if code == ErrorCode.JS_RUNTIME_MISSING and deno_path():
                continue  # Deno vorhanden → anderes Problem
            return ClipError(code, text, hint, detail=msg)
    return ClipError(ErrorCode.DOWNLOAD_FAILED, "Download fehlgeschlagen.",
                     "yt-dlp aktualisieren (uv sync --upgrade-package yt-dlp) und erneut versuchen.", detail=msg)


class _Logger:
    def debug(self, msg: str) -> None:
        if not msg.startswith("[debug]"):
            log.debug(msg)

    def info(self, msg: str) -> None:
        log.debug(msg)

    def warning(self, msg: str) -> None:
        log.info(msg)

    def error(self, msg: str) -> None:
        log.warning(msg)


def base_opts() -> dict[str, Any]:
    s = get_settings()
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,
        "logger": _Logger(),
        "ffmpeg_location": ffmpeg_path(),
        "retries": 5,
        "fragment_retries": 10,
        "concurrent_fragment_downloads": 4,
        "socket_timeout": 30,
    }
    if s.cookies_file:
        opts["cookiefile"] = s.cookies_file
    if s.cookies_from_browser:
        opts["cookiesfrombrowser"] = (s.cookies_from_browser,)
    return opts


def extract_info(ref: SourceRef, *, extra: dict | None = None) -> dict:
    try:
        with yt_dlp.YoutubeDL({**base_opts(), "skip_download": True, **(extra or {})}) as ydl:
            info = ydl.extract_info(ref.url, download=False)
            return ydl.sanitize_info(info)  # type: ignore[return-value]
    except (DownloadError, ExtractorError) as e:
        raise map_error(e) from e


def summarize(info: dict) -> dict:
    """Relevante Metadaten für Projekt und Highlight-Erkennung."""
    return {
        "title": info.get("title") or info.get("fulltitle") or "",
        "channel": info.get("channel") or info.get("uploader") or "",
        "duration": float(info.get("duration") or 0),
        "thumbnail": info.get("thumbnail") or "",
        "is_live": bool(info.get("is_live")),
        "chapters": [
            {"start": c.get("start_time", 0), "end": c.get("end_time", 0), "title": c.get("title", "")}
            for c in (info.get("chapters") or [])
        ],
        "heatmap": [
            {"start": h.get("start_time", 0), "end": h.get("end_time", 0), "value": h.get("value", 0)}
            for h in (info.get("heatmap") or [])
        ],
        "width": info.get("width") or 0,
        "height": info.get("height") or 0,
        "fps": info.get("fps") or 0,
        "max_height": max((f.get("height") or 0 for f in info.get("formats") or []), default=0),
        "tags": [str(x) for x in (info.get("tags") or [])][:20],
        "categories": [str(x) for x in (info.get("categories") or [])][:5],
    }


def _hook(cb: Callable[[float], None] | None, check: Callable[[], None] | None) -> Callable[[dict], None]:
    state = {"parts": 0, "last_file": None}

    def hook(d: dict) -> None:
        if check:
            check()
        if not cb:
            return
        if d.get("filename") != state["last_file"]:
            state["last_file"] = d.get("filename")
            state["parts"] += 1
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            frac = (d.get("downloaded_bytes") or 0) / total if total else 0.0
            if not frac and d.get("fragment_count"):
                frac = (d.get("fragment_index") or 0) / d["fragment_count"]
            # Video (Teil 1) ≈ 85 %, Audio (Teil 2) ≈ 15 %
            cb(frac * 0.85 if state["parts"] <= 1 else 0.85 + frac * 0.15)

    return hook


def download_proxy(ref: SourceRef, dest_dir: Path, *, on_progress: Callable[[float], None] | None = None,
                   check_cancel: Callable[[], None] | None = None) -> Path:
    """Lädt eine kleine, browserfreundliche Arbeitskopie (H.264/AAC, ≤ proxy_height) für Analyse und Vorschau."""
    h = get_settings().proxy_height
    out = dest_dir / "proxy.%(ext)s"
    opts = {
        **base_opts(),
        "outtmpl": str(out),
        "format": f"bv*[height<={h}]+ba/b[height<={h}]/wv*+ba/w",
        "format_sort": [f"res:{h}", "vcodec:h264", "acodec:aac", "proto:https"],
        "merge_output_format": "mp4",
        "continuedl": True,  # abgebrochene Downloads (.part) werden beim Fortsetzen weitergeladen
        "progress_hooks": [_hook(on_progress, check_cancel)],
        "postprocessor_args": {"merger": ["-movflags", "+faststart"]},
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([ref.url])
    except (DownloadError, ExtractorError) as e:
        raise map_error(e) from e
    files = sorted(dest_dir.glob("proxy.*"), key=lambda p: p.stat().st_size, reverse=True)
    files = [f for f in files if f.suffix in (".mp4", ".mkv", ".webm")]
    if not files:
        raise ClipError(ErrorCode.DOWNLOAD_FAILED, "Proxy-Datei wurde nicht erzeugt.")
    return files[0]


def _stream_kinds(f: dict, headers: dict, single: bool) -> tuple[bool, bool]:
    """Enthält das Format Video und/oder Audio?

    yt-dlp meldet „none“, wenn eine Spur sicher fehlt, aber None, wenn es den Codec nicht kennt – z. B. bei
    Twitch-Clips. Unbekannt heißt nicht „fehlt“: dann per ffprobe nachsehen, notfalls aus Auflösung ableiten.
    """
    vc, ac = f.get("vcodec"), f.get("acodec")
    if vc not in (None, "none") and ac not in (None, "none"):
        return True, True
    if vc is None or ac is None:
        try:
            from .media import probe

            # ffprobe braucht dieselben Header wie der Download
            info = _probe_http(f["url"], headers) if headers else probe(f["url"])
            return (info["has_video"] if vc is None else vc != "none",
                    info["has_audio"] if ac is None else ac != "none")
        except Exception as e:  # noqa: BLE001 – Netz/ffprobe-Fehler: auf Heuristik zurückfallen
            log.info("ffprobe für Formatprüfung fehlgeschlagen: %s", e)
    has_video = vc != "none" and (vc is not None or bool(f.get("height") or f.get("width")) or single)
    has_audio = ac != "none" and (ac is not None or single)
    return has_video, has_audio


def _probe_http(url: str, headers: dict) -> dict:
    import json
    import subprocess

    from ..system.binaries import NO_WINDOW, ffprobe_path

    hdr = "".join(f"{k}: {v}\r\n" for k, v in headers.items())
    out = subprocess.run([ffprobe_path(), "-v", "error", "-rw_timeout", "15000000", "-headers", hdr,
                          "-print_format", "json", "-show_streams", url],
                         capture_output=True, text=True, timeout=40, creationflags=NO_WINDOW)
    streams = json.loads(out.stdout or "{}").get("streams", []) if out.returncode == 0 else None
    if streams is None:
        raise RuntimeError(out.stderr[-300:])
    kinds = {s.get("codec_type") for s in streams}
    return {"has_video": "video" in kinds, "has_audio": "audio" in kinds}


def resolve_streams(ref: SourceRef, max_height: int) -> dict:
    """Ermittelt direkte Stream-URLs in bestmöglicher Qualität (bis max_height).

    Der Export liest daraus nur den benötigten Abschnitt direkt mit ffmpeg (framegenau, ein einziger Encode).
    """
    h = max_height
    # SDR-Spur bevorzugen: HDR (PQ/HLG) müsste für Social-Media-Uploads ohnehin auf BT.709 getonemappt werden
    fmt = (f"bv*[height<={h}][dynamic_range=SDR]+ba/"
           f"bv*[height<={h}]+ba/b[height<={h}]/bv*+ba/b")
    info = extract_info(ref, extra={
        "format": fmt,
        # Höchste Auflösung, dann höchste FPS, dann höchste Bitrate (Video und Audio) – Codec egal, da neu encodiert
        "format_sort": [f"res:{h}", "fps", "tbr", "abr", "asr"],
    })
    req = info.get("requested_formats") or [info]
    inputs = []
    for f in req:
        headers = f.get("http_headers") or info.get("http_headers") or {}
        has_video, has_audio = _stream_kinds(f, headers, single=len(req) == 1)
        inputs.append({
            "url": f["url"],
            "headers": headers,
            "has_video": has_video,
            "has_audio": has_audio,
            "height": f.get("height"),
            "width": f.get("width"),
            "fps": f.get("fps"),
            "format_id": f.get("format_id"),
            "protocol": f.get("protocol"),
            "dynamic_range": f.get("dynamic_range"),
        })
    v = next((i for i in inputs if i["has_video"]), None)
    return {"inputs": inputs, "height": v["height"] if v else None, "width": v["width"] if v else None,
            "fps": v["fps"] if v else None,
            "hdr": bool(v and v.get("dynamic_range") not in (None, "SDR")),
            "hdr_transfer": "arib-std-b67" if v and v.get("dynamic_range") == "HLG" else "smpte2084",
            "format": "+".join(i["format_id"] or "?" for i in inputs)}
