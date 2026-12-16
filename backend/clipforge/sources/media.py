"""ffprobe/ffmpeg-Hilfen: Metadaten, Progress-Parsing, Prozessstart."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from ..core.errors import ClipError, ErrorCode
from ..system.binaries import NO_WINDOW, ffmpeg_path, ffprobe_path

if TYPE_CHECKING:
    from ..jobs.manager import JobContext


def probe(path: Path | str) -> dict:
    out = subprocess.run(
        [ffprobe_path(), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        capture_output=True, text=True, creationflags=NO_WINDOW,
    )
    if out.returncode != 0:
        raise ClipError(ErrorCode.DOWNLOAD_FAILED, "Mediendatei ist beschädigt oder unlesbar.", detail=out.stderr)
    data = json.loads(out.stdout or "{}")
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    a = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    fps = 0.0
    if v and v.get("avg_frame_rate", "0/0") != "0/0":
        n, d = v["avg_frame_rate"].split("/")
        fps = float(n) / float(d) if float(d) else 0.0
    return {
        "duration": float(data.get("format", {}).get("duration") or 0),
        "width": int(v.get("width", 0)) if v else 0,
        "height": int(v.get("height", 0)) if v else 0,
        "fps": round(fps, 3),
        "has_audio": a is not None,
        "has_video": v is not None,
        "vcodec": v.get("codec_name") if v else None,
        "acodec": a.get("codec_name") if a else None,
        "color_transfer": v.get("color_transfer") if v else None,
        "color_space": v.get("color_space") if v else None,
        "pix_fmt": v.get("pix_fmt") if v else None,
    }


def check_disk(path: Path, need_bytes: int = 500 * 1024 * 1024) -> None:
    free = shutil.disk_usage(path).free
    if free < need_bytes:
        raise ClipError(ErrorCode.DISK_FULL, f"Nur noch {free // 2**20} MB frei auf dem Datenlaufwerk.",
                        "Speicher freigeben oder CLIPFORGE_DATA_DIR auf ein anderes Laufwerk legen.")


_TIME_RE = re.compile(r"out_time_(?:us|ms)=(\d+)")


def run_ffmpeg(args: list[str], *, duration: float, ctx: JobContext | None = None,
               on_progress: Callable[[float], None] | None = None, cwd: Path | None = None,
               error_code: ErrorCode = ErrorCode.RENDER_FAILED, error_msg: str = "ffmpeg ist fehlgeschlagen.") -> None:
    """Startet ffmpeg mit maschinenlesbarem Fortschritt (-progress pipe:1)."""
    cmd = [ffmpeg_path(), "-hide_banner", "-nostdin", "-y", "-progress", "pipe:1", "-nostats", "-loglevel", "error",
           *args]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=cwd,
                            creationflags=NO_WINDOW, encoding="utf-8", errors="replace")
    if ctx:
        ctx.track(proc)
    stderr_lines: list[str] = []

    import threading

    def drain() -> None:
        assert proc.stderr
        for line in proc.stderr:
            stderr_lines.append(line)
            if len(stderr_lines) > 200:
                del stderr_lines[:100]

    t = threading.Thread(target=drain, daemon=True)
    t.start()
    assert proc.stdout
    for line in proc.stdout:
        m = _TIME_RE.match(line.strip())
        if m and duration > 0:
            frac = int(m.group(1)) / 1_000_000 / duration
            if on_progress:
                on_progress(min(frac, 1.0))
        if ctx:
            ctx.check_cancel()
    proc.wait()
    t.join(timeout=2)
    if ctx:
        ctx.check_cancel()
    if proc.returncode != 0:
        detail = "".join(stderr_lines)
        if "No space left" in detail:
            raise ClipError(ErrorCode.DISK_FULL, "Kein Speicherplatz mehr frei.", detail=detail)
        raise ClipError(error_code, error_msg, "Details im Log. Häufig: beschädigte Quelle oder ungültige Zeiten.",
                        detail=" ".join(cmd) + "\n\n" + detail)
