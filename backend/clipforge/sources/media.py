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
               error_code: ErrorCode = ErrorCode.RENDER_FAILED, error_msg: str = "ffmpeg ist fehlgeschlagen.",
               stall_timeout: float | None = 60.0) -> None:
    """Startet ffmpeg mit maschinenlesbarem Fortschritt (-progress pipe:1).

    Watchdog: Kommt stall_timeout Sekunden lang kein Fortschritt (weder Zeit noch Dateigröße wächst), wird ffmpeg
    beendet und RENDER_STALLED gemeldet – der Aufrufer kann dann neu starten. Unter Windows blieb ffmpeg in
    seltenen Fällen kurz vor dem Ende stehen und blockierte sonst die ganze Export-Warteschlange.
    """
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
    import time

    state = {"last": time.monotonic(), "mark": ("", ""), "stalled": False}
    done = threading.Event()

    def watchdog() -> None:
        while not done.wait(2.0):
            if stall_timeout and time.monotonic() - state["last"] > stall_timeout and proc.poll() is None:
                state["stalled"] = True
                try:
                    proc.kill()
                except OSError:
                    pass
                return

    w = threading.Thread(target=watchdog, daemon=True)
    w.start()
    assert proc.stdout
    out_time = size = ""
    for line in proc.stdout:
        line = line.strip()
        m = _TIME_RE.match(line)
        if m:
            out_time = m.group(1)
            if duration > 0 and on_progress:
                on_progress(min(int(out_time) / 1_000_000 / duration, 1.0))
        elif line.startswith("total_size="):
            size = line[11:]
        if (out_time, size) != state["mark"]:
            state["mark"], state["last"] = (out_time, size), time.monotonic()
        if ctx:
            ctx.check_cancel()
    proc.wait()
    done.set()
    t.join(timeout=2)
    if ctx:
        ctx.check_cancel()
    if state["stalled"]:
        raise ClipError(ErrorCode.RENDER_STALLED, f"ffmpeg kam {int(stall_timeout or 0)} s lang nicht weiter.",
                        "Wird automatisch neu gestartet; sonst „Fortsetzen“.", detail="".join(stderr_lines)[-4000:])
    if proc.returncode != 0:
        detail = "".join(stderr_lines)
        if "No space left" in detail:
            raise ClipError(ErrorCode.DISK_FULL, "Kein Speicherplatz mehr frei.", detail=detail)
        raise ClipError(error_code, error_msg, "Details im Log. Häufig: beschädigte Quelle oder ungültige Zeiten.",
                        detail=" ".join(cmd) + "\n\n" + detail)
