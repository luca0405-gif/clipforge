"""Transkription inkl. Wort-Zeitstempeln.

- „Genau“: faster-whisper (SYSTRAN/faster-whisper, MIT) auf CPU oder CUDA.
- „Schnell (GPU)“: whisper.cpp im ffmpeg-Filter über Vulkan – läuft auch auf AMD/Intel (siehe whisper_gpu.py).
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from ..core.config import get_settings
from ..core.errors import ClipError, ErrorCode
from ..system.binaries import cuda_available
from . import whisper_gpu

log = logging.getLogger("clipforge.whisper")

_model_cache: dict[tuple, object] = {}


def pick_model(device_override: str | None = None, model_override: str | None = None) -> tuple[str, str, str]:
    s = get_settings()
    device = device_override or s.whisper_device
    if device == "auto":
        # NVIDIA → CUDA; sonst whisper.cpp über Vulkan (AMD/Intel, ~6× schneller als CPU), falls ffmpeg es kann
        device = "cuda" if cuda_available() else ("vulkan" if whisper_gpu.filter_available() else "cpu")
    model = model_override or s.whisper_model
    if model == "auto":
        # Maximale Qualität: mit CUDA large-v3, sonst das deutlich schnellere large-v3-turbo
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
               check_cancel: Callable[[], None] | None = None, partial: Path | None = None,
               device: str | None = None, language: str | None = None, model: str | None = None,
               precise: bool = False, hotwords: str | None = None) -> dict:
    """Transkribiert mit Wort-Zeitstempeln.

    partial: Zwischenstand-Datei. Sie wird laufend geschrieben; nach einem Abbruch oder Neustart geht es ab dem
    letzten fertigen Satz weiter (nur der Rest der Audiospur wird transkribiert).
    hotwords: Wörter, die Whisper bevorzugt schreibt (nur CPU/CUDA). Kann Wörter erfinden, siehe vocab.fuse().
    """
    import json
    import subprocess
    import time

    from ..system.binaries import NO_WINDOW, ffmpeg_path

    model_name, device, compute = pick_model(device, model)
    if device == "vulkan":
        try:
            return _transcribe_vulkan(src, duration, model_name, on_progress=on_progress,
                                      check_cancel=check_cancel, partial=partial, language=language)
        except ClipError as e:
            if get_settings().whisper_device != "auto":
                raise
            # Automatik: bei Treiber-/Vulkan-Problemen still auf die CPU ausweichen
            log.warning("GPU-Transkription fehlgeschlagen, weiche auf CPU aus: %s %s", e.message, e.detail)
            model_name, device, compute = model_name, "cpu", "int8"
    lang = get_settings().whisper_language or language or None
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
        # precise (kurzer Clip für Untertitel): Sprachfilter deutlich toleranter, damit Rufe/verstellte Stimmen
        # über Musik nicht als „keine Sprache“ verworfen werden; ohne Bezug auf den Vorsatz, damit sich Whisper
        # nicht in Wiederholungen festbeißt.
        vad = ({"threshold": 0.2, "min_silence_duration_ms": 300, "speech_pad_ms": 300} if precise
               else {"min_silence_duration_ms": 500})
        segments, info = model.transcribe(  # type: ignore[attr-defined]
            audio_in, language=lang, word_timestamps=True, vad_filter=True, beam_size=5, vad_parameters=vad,
            condition_on_previous_text=not precise, hotwords=hotwords,
            **({"no_speech_threshold": 0.8, "log_prob_threshold": -1.5} if precise else {}),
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


def _load_partial(partial: Path | None, key: str) -> tuple[list[dict], str | None]:
    import json

    if partial and partial.exists():
        try:
            prev = json.loads(partial.read_text(encoding="utf-8"))
            if prev.get("model") == key:
                return prev.get("segments") or [], prev.get("language")
        except (OSError, ValueError):
            pass
    return [], None


def _write_partial(partial: Path | None, key: str, lang: str | None, segments: list[dict]) -> None:
    import json

    if not partial:
        return
    tmp = partial.with_suffix(".tmp")
    tmp.write_text(json.dumps({"language": lang, "model": key, "segments": segments}, ensure_ascii=False),
                   encoding="utf-8")
    tmp.replace(partial)


def _transcribe_vulkan(src: Path, duration: float, model_name: str, *,
                       on_progress: Callable[[float], None] | None,
                       check_cancel: Callable[[], None] | None, partial: Path | None,
                       language: str | None = None) -> dict:
    key = f"{model_name}@vulkan"
    lang = get_settings().whisper_language or language or None
    done, prev_lang = _load_partial(partial, key)
    lang = lang or prev_lang
    offset = float(done[-1]["end"]) if done else 0.0
    if offset >= duration - 1:
        return {"language": lang or "", "model": model_name, "device": "vulkan", "segments": done}
    if on_progress and duration > 0 and offset:
        on_progress(offset / duration)

    def keep(segs: list[dict]) -> None:
        _write_partial(partial, key, lang, done + segs)

    segs, detected = whisper_gpu.transcribe_gpu(
        src, duration, model=model_name, language=lang or "", offset=offset, on_progress=on_progress,
        check_cancel=check_cancel, on_segments=keep)
    out = done + segs
    lang = lang or detected or detect_language(src, duration)
    if partial:
        partial.unlink(missing_ok=True)
    return {"language": lang or "", "model": model_name, "device": "vulkan", "segments": out}


def detect_language(src: Path, duration: float, samples: int = 5) -> str:
    """Sprache über mehrere 30-s-Stellen des ganzen Videos bestimmen (faster-whisper, CPU).

    Nötig, weil der ffmpeg-whisper-Filter keine Sprache ausgibt – und ein kurzer Clip allein oft falsch erkannt
    wird (Rufe/Musik → „Englisch“), obwohl das Video deutsch ist.
    """
    import subprocess

    import numpy as np

    from ..system.binaries import NO_WINDOW, ffmpeg_path

    chunks = []
    span = 30.0
    for i in range(samples):
        at = max(0.0, (duration - span) * (i + 1) / (samples + 1)) if duration > span else 0.0
        r = subprocess.run([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-ss", f"{at:.2f}", "-t", f"{span}",
                            "-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                           capture_output=True, creationflags=NO_WINDOW)
        if r.returncode == 0 and r.stdout:
            chunks.append(np.frombuffer(r.stdout, dtype=np.float32))
        if duration <= span:
            break
    if not chunks:
        return ""
    model_name, _, _ = pick_model("cpu")
    model = _load(model_name, "cpu", "int8")
    try:
        lang, prob, _ = model.detect_language(  # type: ignore[attr-defined]
            np.concatenate(chunks), vad_filter=True, language_detection_segments=len(chunks))
    except Exception as e:  # noqa: BLE001 – ohne Sprache rät Whisper später selbst
        log.warning("Spracherkennung fehlgeschlagen: %s", e)
        return ""
    log.info("Sprache erkannt: %s (%.0f %%)", lang, prob * 100)
    return lang or ""
