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
               check_cancel: Callable[[], None] | None = None) -> dict:
    model_name, device, compute = pick_model()
    model = _load(model_name, device, compute)
    lang = get_settings().whisper_language or None
    try:
        segments, info = model.transcribe(  # type: ignore[attr-defined]
            str(src), language=lang, word_timestamps=True, vad_filter=True, beam_size=5,
            vad_parameters={"min_silence_duration_ms": 500},
        )
        out = []
        for seg in segments:
            if check_cancel:
                check_cancel()
            out.append({
                "start": round(seg.start, 3), "end": round(seg.end, 3), "text": seg.text.strip(),
                "words": [{"start": round(w.start, 3), "end": round(w.end, 3), "word": w.word,
                           "p": round(w.probability, 3)} for w in (seg.words or [])],
            })
            if on_progress and duration > 0:
                on_progress(min(1.0, seg.end / duration))
    except ClipError:
        raise
    except Exception as e:
        if type(e).__name__ == "Cancelled":
            raise
        raise ClipError(ErrorCode.TRANSCRIBE_FAILED, "Transkription fehlgeschlagen.", detail=str(e)) from e
    return {"language": info.language, "model": model_name, "device": device, "segments": out}
