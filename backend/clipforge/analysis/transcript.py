"""Transkription mit faster-whisper (SYSTRAN/faster-whisper, MIT) inkl. Wort-Zeitstempeln."""
from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from ..core.config import get_settings
from ..core.errors import ClipError, ErrorCode
from ..system.binaries import cuda_available

log = logging.getLogger("clipforge.whisper")

_model_cache: dict[tuple, object] = {}


def pick_model() -> tuple[str, str, str]:
    s = get_settings()
    device = s.whisper_device
    if device == "auto":
        device = "cuda" if cuda_available() else "cpu"
    model = s.whisper_model
    if model == "auto":
        # Maximale Qualität: auf der GPU large-v3, auf der CPU das deutlich schnellere large-v3-turbo
        model = "large-v3" if device == "cuda" else "large-v3-turbo"
    compute = "float16" if device == "cuda" else "int8"
    return model, device, compute


def _load(model: str, device: str, compute: str):
    key = (model, device, compute)
    if key not in _model_cache:
        from faster_whisper import WhisperModel

        try:
            _model_cache.clear()  # nur ein Modell im Speicher halten
            _model_cache[key] = WhisperModel(model, device=device, compute_type=compute,
                                             download_root=str(get_settings().models_dir))
        except Exception as e:
            raise ClipError(ErrorCode.TRANSCRIBE_FAILED, f"Whisper-Modell '{model}' konnte nicht geladen werden.",
                            "Beim ersten Start wird das Modell von huggingface.co geladen – Internet prüfen. "
                            "Bei CUDA-Fehlern in den Einstellungen 'cpu' wählen.", detail=str(e)) from e
    return _model_cache[key]


def transcribe(src: Path, duration: float, *, on_progress: Callable[[float], None] | None = None,
               check_cancel: Callable[[], None] | None = None, partial: Path | None = None) -> dict:
    """Transkribiert mit Wort-Zeitstempeln.

    partial: Zwischenstand-Datei. Sie wird laufend geschrieben; nach einem Abbruch oder Neustart geht es ab dem
    letzten fertigen Satz weiter (nur der Rest der Audiospur wird transkribiert).
    """
    import json
    import subprocess
    import time

    from ..system.binaries import NO_WINDOW, ffmpeg_path

    model_name, device, compute = pick_model()
    lang = get_settings().whisper_language or None
    done: list[dict] = []
    if partial and partial.exists():
        try:
            prev = json.loads(partial.read_text(encoding="utf-8"))
            if prev.get("model") == model_name:
                done = prev.get("segments") or []
                lang = lang or prev.get("language")
        except (OSError, ValueError):
            done = []
    offset = float(done[-1]["end"]) if done else 0.0
    if offset >= duration - 1:
        return {"language": lang or "", "model": model_name, "device": device, "segments": done}
    model = _load(model_name, device, compute)
    audio_in: str = str(src)
    tmp_wav: Path | None = None
    if offset > 0:
        # Nur den Rest dekodieren (16 kHz mono reicht Whisper); spart bei langen VODs viel Zeit
        tmp_wav = (partial or src).with_name("transcript_resume.wav")
        r = subprocess.run([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{offset:.3f}", "-i",
                            str(src), "-vn", "-ac", "1", "-ar", "16000", str(tmp_wav)], capture_output=True,
                           creationflags=NO_WINDOW)
        if r.returncode != 0:
            tmp_wav, offset, done = None, 0.0, []
        else:
            audio_in = str(tmp_wav)
            if on_progress and duration > 0:
                on_progress(offset / duration)

    def save(final: bool = False) -> None:
        if not partial:
            return
        tmp = partial.with_suffix(".tmp")
        tmp.write_text(json.dumps({"language": lang, "model": model_name, "segments": out}, ensure_ascii=False),
                       encoding="utf-8")
        tmp.replace(partial)

    out = list(done)
    last_save = time.monotonic()
    try:
        segments, info = model.transcribe(  # type: ignore[attr-defined]
            audio_in, language=lang, word_timestamps=True, vad_filter=True, beam_size=5,
            vad_parameters={"min_silence_duration_ms": 500},
        )
        lang = lang or info.language
        for seg in segments:
            if check_cancel:
                check_cancel()
            out.append({
                "start": round(seg.start + offset, 3), "end": round(seg.end + offset, 3), "text": seg.text.strip(),
                "words": [{"start": round(w.start + offset, 3), "end": round(w.end + offset, 3), "word": w.word,
                           "p": round(w.probability, 3)} for w in (seg.words or [])],
            })
            if time.monotonic() - last_save > 20:
                save()
                last_save = time.monotonic()
            if on_progress and duration > 0:
                on_progress(min(1.0, (seg.end + offset) / duration))
    except ClipError:
        save()
        raise
    except BaseException as e:
        save()
        if type(e).__name__ == "Cancelled" or not isinstance(e, Exception):
            raise
        raise ClipError(ErrorCode.TRANSCRIBE_FAILED, "Transkription fehlgeschlagen.",
                        "Mit „Fortsetzen“ geht es ab dem letzten fertigen Satz weiter.", detail=str(e)) from e
    finally:
        if tmp_wav:
            tmp_wav.unlink(missing_ok=True)
    if partial:
        partial.unlink(missing_ok=True)
    return {"language": lang or "", "model": model_name, "device": device, "segments": out}
