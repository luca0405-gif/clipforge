"""Findet und prüft externe Programme (ffmpeg, ffprobe, deno, TwitchDownloaderCLI) und Hardware-Encoder."""
from __future__ import annotations

import functools
import platform
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass

from ..core.config import get_settings
from ..core.errors import ClipError, ErrorCode

IS_WINDOWS = platform.system() == "Windows"
NO_WINDOW = 0x08000000 if IS_WINDOWS else 0  # CREATE_NO_WINDOW: keine Konsolenfenster unter Windows

INSTALL_HINTS = {
    "ffmpeg": "Windows: winget install Gyan.FFmpeg  ·  macOS: brew install ffmpeg  ·  Linux: apt install ffmpeg",
    "ffprobe": "Wird mit ffmpeg installiert (winget install Gyan.FFmpeg).",
    "deno": "Windows: winget install DenoLand.Deno  ·  macOS/Linux: curl -fsSL https://deno.land/install.sh | sh",
    "TwitchDownloaderCLI": "Download: https://github.com/lay295/TwitchDownloader/releases (CLI-Zip), "
    "Pfad in den Einstellungen eintragen oder in PATH legen.",
}


@dataclass
class BinaryStatus:
    name: str
    found: bool
    path: str
    version: str
    required: bool
    purpose: str
    hint: str


def _run(args: list[str], timeout: float = 15) -> str:
    try:
        out = subprocess.run(args, capture_output=True, text=True, timeout=timeout, creationflags=NO_WINDOW)
        return (out.stdout or "") + (out.stderr or "")
    except (OSError, subprocess.SubprocessError):
        return ""


def _which(name: str, override: str = "") -> str:
    if override:
        return override if shutil.which(override) or _exists(override) else ""
    return shutil.which(name) or ""


def _exists(p: str) -> bool:
    from pathlib import Path

    return Path(p).is_file()


def ffmpeg_path() -> str:
    p = _which("ffmpeg", get_settings().ffmpeg_path)
    if not p:
        raise ClipError(ErrorCode.BINARY_MISSING, "ffmpeg wurde nicht gefunden.", INSTALL_HINTS["ffmpeg"])
    return p


def ffprobe_path() -> str:
    p = _which("ffprobe", get_settings().ffprobe_path)
    if not p:
        raise ClipError(ErrorCode.BINARY_MISSING, "ffprobe wurde nicht gefunden.", INSTALL_HINTS["ffprobe"])
    return p


def twitch_downloader_path() -> str:
    s = get_settings().twitch_downloader_path
    return _which("TwitchDownloaderCLI", s) or _which("twitchdownloadercli")


def deno_path() -> str:
    return _which("deno")


def _version(path: str, flag: str, pattern: str) -> str:
    if not path:
        return ""
    m = re.search(pattern, _run([path, flag]))
    return m.group(1) if m else "?"


def check_all() -> list[BinaryStatus]:
    s = get_settings()
    ff = _which("ffmpeg", s.ffmpeg_path)
    fp = _which("ffprobe", s.ffprobe_path)
    de = deno_path()
    td = twitch_downloader_path()
    import yt_dlp.version

    return [
        BinaryStatus("ffmpeg", bool(ff), ff, _version(ff, "-version", r"ffmpeg version (\S+)"), True,
                     "Schnitt, Render, Untertitel, Audioanalyse", INSTALL_HINTS["ffmpeg"]),
        BinaryStatus("ffprobe", bool(fp), fp, _version(fp, "-version", r"ffprobe version (\S+)"), True,
                     "Medien-Metadaten", INSTALL_HINTS["ffprobe"]),
        BinaryStatus("yt-dlp", True, "python-modul", yt_dlp.version.__version__, True,
                     "Download von YouTube und Twitch", "uv sync im backend-Ordner"),
        BinaryStatus("deno", bool(de), de, _version(de, "--version", r"deno (\S+)"), False,
                     "JS-Runtime, die yt-dlp für YouTube benötigt", INSTALL_HINTS["deno"]),
        BinaryStatus("TwitchDownloaderCLI", bool(td), td, _version(td, "--version", r"(\d+\.\d+\.\d+)"), False,
                     "Twitch-Chat für Highlight-Erkennung", INSTALL_HINTS["TwitchDownloaderCLI"]),
    ]


@functools.lru_cache(maxsize=1)
def available_encoders() -> list[str]:
    """Liefert H.264-Encoder, die auf dieser Maschine wirklich funktionieren (Testencode von 1 Frame)."""
    try:
        ff = ffmpeg_path()
    except ClipError:
        return []
    listed = _run([ff, "-hide_banner", "-encoders"])
    usable = []
    for enc in ("h264_nvenc", "h264_qsv", "h264_amf", "libx264"):
        if enc not in listed:
            continue
        if enc == "libx264":
            usable.append(enc)
            continue
        out = subprocess.run(
            [ff, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.1",
             "-frames:v", "1", "-c:v", enc, "-f", "null", "-"],
            capture_output=True, timeout=20, creationflags=NO_WINDOW,
        )
        if out.returncode == 0:
            usable.append(enc)
    return usable


@functools.lru_cache(maxsize=1)
def available_filters() -> frozenset[str]:
    """Funktionstest optionaler Filter/Bibliotheken (soxr, zscale, cas), die nicht jeder ffmpeg-Build enthält."""
    tests = {
        "soxr": ["-f", "lavfi", "-i", "anullsrc=r=44100", "-t", "0.05", "-af", "aresample=48000:resampler=soxr"],
        "zscale": ["-f", "lavfi", "-i", "color=c=gray:s=64x64:d=0.04", "-vf", "zscale=t=linear,format=gbrpf32le"],
        "cas": ["-f", "lavfi", "-i", "color=c=gray:s=64x64:d=0.04", "-vf", "cas=strength=0.3"],
    }
    ok = set()
    try:
        ff = ffmpeg_path()
    except ClipError:
        return frozenset()
    for name, args in tests.items():
        r = subprocess.run([ff, "-hide_banner", "-loglevel", "error", *args, "-f", "null", "-"],
                           capture_output=True, timeout=20, creationflags=NO_WINDOW)
        if r.returncode == 0:
            ok.add(name)
    return frozenset(ok)


HW_ENCODERS = ("h264_nvenc", "h264_qsv", "h264_amf")


def pick_encoder(mode: str = "auto") -> str:
    """mode: auto (Einstellungen, sonst GPU vor CPU), gpu (Hardware erzwingen), cpu (libx264)."""
    s = get_settings()
    pref = s.encoder
    encs = available_encoders()
    if mode == "cpu":
        if "libx264" in encs:
            return "libx264"
        raise ClipError(ErrorCode.BINARY_MISSING, "libx264 ist in diesem ffmpeg-Build nicht enthalten.",
                        INSTALL_HINTS["ffmpeg"])
    if mode == "gpu":
        for enc in HW_ENCODERS:
            if enc in encs:
                return enc
        raise ClipError(ErrorCode.BINARY_MISSING, "Kein GPU-Encoder verfügbar (NVENC/QSV/AMF).",
                        "Grafiktreiber aktualisieren; NVENC braucht eine NVIDIA-GPU ab GTX 10xx und Treiber ≥ 570. "
                        "Sonst Encoder „CPU“ wählen.")
    if pref != "auto":
        if pref in encs:
            return pref
        raise ClipError(ErrorCode.BINARY_MISSING, f"Encoder {pref} ist nicht verfügbar.",
                        f"Verfügbar: {', '.join(encs) or 'keiner'}. In den Einstellungen auf 'auto' stellen.")
    order = (*HW_ENCODERS, "libx264") if s.prefer_gpu else ("libx264", *HW_ENCODERS)
    for enc in order:
        if enc in encs:
            return enc
    raise ClipError(ErrorCode.BINARY_MISSING, "Kein H.264-Encoder in ffmpeg gefunden.", INSTALL_HINTS["ffmpeg"])


def register_cuda_dlls() -> None:
    """Windows: DLL-Ordner der pip-Pakete nvidia-cublas/cudnn für CTranslate2 auffindbar machen."""
    if not IS_WINDOWS:
        return
    import os
    import sys
    from pathlib import Path

    base = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
    for sub in ("cublas", "cudnn", "cuda_runtime"):
        d = base / sub / "bin"
        if d.is_dir():
            os.add_dll_directory(str(d))
            os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")


@functools.lru_cache(maxsize=1)
def cuda_available() -> bool:
    register_cuda_dlls()
    try:
        import ctranslate2

        return ctranslate2.get_cuda_device_count() > 0
    except Exception:  # noqa: BLE001 – fehlende CUDA-Libs sind kein Fehler
        return False


def system_report() -> dict:
    return {
        "platform": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(),
        "binaries": [asdict(b) for b in check_all()],
        "encoders": available_encoders(),
        "cuda": cuda_available(),
        "whisper_gpu": _whisper_gpu(),
    }


def _whisper_gpu() -> bool:
    from ..analysis.whisper_gpu import filter_available

    return filter_available()
