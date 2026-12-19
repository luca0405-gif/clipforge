"""Audioanalyse über einen ffmpeg-PCM-Stream: Waveform-Peaks für die Timeline und Lautheit pro Sekunde."""
from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

import numpy as np

from ..core.errors import ClipError, ErrorCode
from ..system.binaries import NO_WINDOW, ffmpeg_path

SR = 8000  # reicht für Lautheit und Waveform, hält den Speicher klein


def analyze_audio(src: Path, duration: float, *, on_progress: Callable[[float], None] | None = None,
                  check_cancel: Callable[[], None] | None = None, peaks_per_sec: int | None = None) -> dict:
    """Gibt {'peaks': [...0..100], 'peaks_per_sec': n, 'loudness': [dBFS pro Sekunde]} zurück."""
    if peaks_per_sec is None:
        # Für lange VODs weniger Auflösung, max. ~150k Peaks
        peaks_per_sec = max(1, min(50, int(150_000 / max(duration, 1))))
    win = SR // peaks_per_sec
    proc = subprocess.Popen(
        [ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(src), "-vn", "-ac", "1",
         "-ar", str(SR), "-f", "s16le", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WINDOW,
    )
    assert proc.stdout
    peaks: list[np.ndarray] = []
    rms_sec: list[float] = []
    carry = np.zeros(0, dtype=np.int16)
    sec_carry = np.zeros(0, dtype=np.float32)
    read = 0
    chunk_bytes = SR * 2 * 10  # 10 s pro Lesevorgang
    while True:
        buf = proc.stdout.read(chunk_bytes)
        if not buf:
            break
        if check_cancel:
            try:
                check_cancel()
            except BaseException:
                proc.kill()
                raise
        data = np.concatenate([carry, np.frombuffer(buf, dtype=np.int16)])
        n = (len(data) // win) * win
        blocks = data[:n].reshape(-1, win)
        peaks.append(np.abs(blocks.astype(np.int32)).max(axis=1))
        carry = data[n:]
        f = np.concatenate([sec_carry, data[:n].astype(np.float32) / 32768.0])
        m = (len(f) // SR) * SR
        if m:
            sec = f[:m].reshape(-1, SR)
            rms_sec.extend((20 * np.log10(np.sqrt((sec**2).mean(axis=1)) + 1e-6)).tolist())
        sec_carry = f[m:]
        read += len(buf)
        if on_progress and duration > 0:
            on_progress(min(1.0, read / (SR * 2 * duration)))
    proc.wait()
    if proc.returncode != 0:
        err = proc.stderr.read().decode(errors="replace") if proc.stderr else ""
        raise ClipError(ErrorCode.DOWNLOAD_FAILED, "Audiospur konnte nicht gelesen werden.", detail=err)
    p = np.concatenate(peaks) if peaks else np.zeros(0, dtype=np.int32)
    p = np.round(p / 32768.0 * 100).astype(np.int16)
    return {"peaks": p.tolist(), "peaks_per_sec": peaks_per_sec, "loudness": [round(x, 2) for x in rms_sec]}
