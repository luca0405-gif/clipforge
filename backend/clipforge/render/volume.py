"""Lautstärke eines fertigen Videos nachträglich ändern: nur der Ton wird neu geschrieben, das Bild bleibt unangetastet."""
from __future__ import annotations

import contextlib
from pathlib import Path

from ..core.errors import ClipError, ErrorCode
from ..sources.media import probe, run_ffmpeg
from .builder import volume_filter

ORIGINAL = "clip.mp4"


def change(path: Path, settings: dict, volume: float) -> tuple[Path, dict]:
    """→ (neue Datei, neue Einstellungen). Grundlage ist immer das ursprüngliche Video, damit sich mehrfaches Ändern
    nicht aufschaukelt. Neuer Dateiname statt Überschreiben: unter Windows ist die alte Datei beim Abspielen gesperrt."""
    original = path.parent / ORIGINAL
    rendered = float(settings.get("rendered_volume", settings.get("volume", 1.0)))
    settings = {**settings, "volume": volume, "rendered_volume": rendered}
    if not original.exists():
        raise ClipError(ErrorCode.NOT_FOUND, "Datei nicht vorhanden.")
    if volume == rendered:
        out = original
    else:
        if rendered == 0:
            raise ClipError(ErrorCode.CONFLICT, "Dieses Video wurde ohne Ton erstellt.", "Den Clip im Editor mit Ton neu exportieren.")
        info = probe(original)
        if not info["has_audio"]:
            raise ClipError(ErrorCode.CONFLICT, "Dieses Video hat keinen Ton.")
        out = path.parent / f"clip-ton-{round(volume * 100)}.mp4"
        if not out.exists():
            run_ffmpeg(["-i", str(original), "-map", "0:v", "-map", "0:a",
                        "-c:v", "copy", "-af", volume_filter(volume / rendered), "-c:a", "aac", "-b:a", "384k", "-ar", "48000",
                        "-movflags", "+faststart", "ton.tmp.mp4"],
                       duration=info["duration"], cwd=path.parent, error_msg="Lautstärke konnte nicht geändert werden.")
            (path.parent / "ton.tmp.mp4").replace(out)
    for old in path.parent.glob("clip-ton-*.mp4"):
        if old != out:
            with contextlib.suppress(OSError):  # wird gerade abgespielt: beim nächsten Mal
                old.unlink()
    return out, settings
