"""Schnelle Transkription auf der Grafikkarte über den whisper-Filter von ffmpeg (whisper.cpp, Vulkan).

ffmpeg ab 8.0 kann whisper.cpp eingebaut haben (`-af whisper`). Über Vulkan läuft das auf AMD-, Intel- und
NVIDIA-Karten – ohne CUDA und ohne zusätzliches Programm. Auf einer RX 9070 XT gemessen: ~10× Echtzeit
gegenüber ~1,6× mit faster-whisper auf der CPU (gleiches Modell large-v3-turbo).

- `max_len=1` lässt whisper.cpp jedes Wort als eigenes Segment mit Start/Ende ausgeben (Wort-Zeitstempel).
- Der Filter schneidet den Ton alle `queue` Sekunden. whisper.cpp arbeitet innerhalb eines Stücks selbst mit
  gleitendem 30-s-Fenster und verliert dort nichts; nur an den Stück-Grenzen kann ein Wort fehlen. Darum ein langes
  Stück (120 s) statt der im Benchmark genutzten 30 s.
- Das Silero-VAD im Filter (Schnitt in Sprechpausen) ist bewusst AUS: ffmpeg rechnet es auf der CPU und jedes Mal
  über den ganzen Puffer – auf dem PC lief die Transkription damit langsamer als komplett auf der CPU.
- `destination=-` schreibt die JSON-Zeilen nach stdout; so gibt es Fortschritt und Abbruch in Echtzeit.
"""
from __future__ import annotations

import functools
import json
import logging
import re
import subprocess
import threading
import time
from collections.abc import Callable, Iterable
from pathlib import Path

from ..core.config import get_settings
from ..core.errors import ClipError, ErrorCode
from ..system.binaries import NO_WINDOW, ffmpeg_path

log = logging.getLogger("clipforge.whisper_gpu")

MODEL_REPO = "ggerganov/whisper.cpp"
VAD_REPO = "ggml-org/whisper-vad"
VAD_FILE = "ggml-silero-v5.1.2.bin"
QUEUE_SECONDS = 120  # Stücklänge; Fortschritt kommt je Stück (bei ~10× Echtzeit etwa alle 12 s)

# Segmentbildung aus den Einzelwörtern (ähnlich wie faster-whisper Sätze liefert)
SEG_GAP = 0.8
SEG_MAX_DUR = 10.0
SEG_MAX_WORDS = 16
MIN_WORD_DUR = 0.06
_JUNK = re.compile(r"^\s*(\[|\]|BLANK|_|AUDIO|\[BLANK_AUDIO\]|\[ *(Musik|Music|Applaus|Applause)[^\]]*\])\s*$",
                   re.IGNORECASE)


@functools.lru_cache(maxsize=4)
def filter_available(ff: str | None = None) -> bool:
    """True, wenn der ffmpeg-Build den whisper-Filter enthält (ffmpeg ≥ 8 mit --enable-whisper)."""
    try:
        ff = ff or ffmpeg_path()
        r = subprocess.run([ff, "-hide_banner", "-filters"], capture_output=True, text=True, timeout=15,
                           creationflags=NO_WINDOW)
    except (ClipError, OSError, subprocess.SubprocessError):
        return False
    return any(line.split()[1:2] == ["whisper"] for line in r.stdout.splitlines() if line.strip())


def model_dir() -> Path:
    d = get_settings().models_dir / "ggml"
    d.mkdir(parents=True, exist_ok=True)
    return d


def ensure_models(model: str, vad: bool = False) -> tuple[Path, Path | None]:
    """Lädt bei Bedarf ggml-<model>.bin (~1,5 GB bei large-v3-turbo) und optional das Silero-VAD-Modell."""
    d = model_dir()
    name = f"ggml-{model}.bin"
    path = d / name
    if not path.exists():
        try:
            from huggingface_hub import hf_hub_download

            hf_hub_download(MODEL_REPO, name, local_dir=str(d))
        except Exception as e:
            raise ClipError(ErrorCode.TRANSCRIBE_FAILED, f"GPU-Whisper-Modell '{name}' konnte nicht geladen werden.",
                            "Beim ersten Start wird das Modell von huggingface.co geladen – Internet prüfen. "
                            "Sonst in den Einstellungen „Genau (CPU)“ wählen.", detail=str(e)) from e
    if not vad:
        return path, None
    vad_path: Path | None = d / VAD_FILE
    if not vad_path.exists():
        try:
            from huggingface_hub import hf_hub_download

            hf_hub_download(VAD_REPO, VAD_FILE, local_dir=str(d))
        except Exception as e:  # noqa: BLE001 – ohne VAD geht es auch, nur mit festen Schnitten
            log.warning("VAD-Modell nicht verfügbar (%s) – schneide alle %s s", e, QUEUE_SECONDS)
            vad_path = None
    return path, vad_path


def build_filter(model_file: str, vad_file: str | None, language: str, queue: int = QUEUE_SECONDS) -> str:
    """Filterkette. Dateinamen relativ zum Modellordner (cwd), damit Windows-Pfade nicht escaped werden müssen."""
    opts = [f"model={model_file}", f"language={language or 'auto'}", f"queue={queue}", "use_gpu=1",
            "format=json", "max_len=1", "destination=-"]
    if vad_file:
        opts += [f"vad_model={vad_file}", "vad_min_silence_duration=0.3"]
    return "aresample=16000,aformat=channel_layouts=mono," + "whisper=" + ":".join(opts)


def parse_lines(lines: Iterable[str], offset: float = 0.0) -> tuple[list[dict], str]:
    """JSON-Zeilen des Filters → Wörter [{start,end,word}] in Sekunden (+offset) und erkannte Sprache."""
    words: list[dict] = []
    lang = ""
    for line in lines:
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        text = str(d.get("text") or "")
        if not text.strip() or _JUNK.match(text):
            continue
        if d.get("language") and d["language"] != "unknown":
            lang = d["language"]
        start = float(d.get("start", 0)) / 1000 + offset
        end = float(d.get("end", 0)) / 1000 + offset
        word = text if text.startswith(" ") else " " + text
        # Satzzeichen, die whisper.cpp als eigenes „Wort“ ausgibt, an das vorige Wort hängen
        if words and re.fullmatch(r"\s*[.,!?;:…»«\"'-]+\s*", text):
            words[-1]["word"] += text.strip()
            words[-1]["end"] = max(words[-1]["end"], end)
            continue
        words.append({"start": start, "end": max(start, end), "word": word})
    return _fix_times(words), lang


def _max_dur(word: str) -> float:
    return 0.6 + 0.09 * len(word.strip())


def _fix_times(words: list[dict]) -> list[dict]:
    """Wort-Zeiten von whisper.cpp glätten.

    - Mehrere Wörter mit gleichem Start oder Dauer 0: gleichmäßig auf die Zeit bis zum nächsten Wort verteilen.
    - Überlange Wörter (whisper.cpp hängt Pausen/Musik an ein Wort) auf eine plausible Dauer kürzen.
    """
    i, n = 0, len(words)
    while i < n:
        j = i
        while j + 1 < n and words[j + 1]["start"] - words[i]["start"] < 0.02:
            j += 1
        run = words[i:j + 1]
        if len(run) > 1 or run[0]["end"] - run[0]["start"] < MIN_WORD_DUR:
            t0 = run[0]["start"]
            limit = words[j + 1]["start"] if j + 1 < n else t0 + sum(_max_dur(w["word"]) for w in run)
            t1 = max(max(w["end"] for w in run), min(limit, t0 + sum(_max_dur(w["word"]) for w in run)))
            t1 = min(t1, limit) if limit > t0 else t0 + MIN_WORD_DUR * len(run)
            weights = [max(1, len(w["word"].strip())) for w in run]
            total = sum(weights)
            t = t0
            for w, wt in zip(run, weights, strict=True):
                w["start"] = t
                t += (t1 - t0) * wt / total
                w["end"] = max(t, w["start"] + 0.001)
        i = j + 1
    for k, w in enumerate(words):
        w["end"] = min(w["end"], w["start"] + _max_dur(w["word"]))
        if k + 1 < n and w["end"] > words[k + 1]["start"]:
            w["end"] = max(w["start"], words[k + 1]["start"])
        w["start"], w["end"] = round(w["start"], 3), round(w["end"], 3)
    return words


def group_segments(words: list[dict]) -> list[dict]:
    """Einzelwörter zu Sätzen bündeln (Pausen, Satzende, Maximallänge) – im Format von faster-whisper."""
    segs: list[dict] = []
    cur: list[dict] = []

    def flush() -> None:
        if cur:
            segs.append({"start": cur[0]["start"], "end": cur[-1]["end"],
                         "text": "".join(w["word"] for w in cur).strip(),
                         "words": [{**w, "p": 1.0} for w in cur]})
            cur.clear()

    for w in words:
        if cur and (w["start"] - cur[-1]["end"] > SEG_GAP or w["end"] - cur[0]["start"] > SEG_MAX_DUR
                    or len(cur) >= SEG_MAX_WORDS):
            flush()
        cur.append(w)
        if w["word"].rstrip().endswith((".", "!", "?", "…")):
            flush()
    flush()
    return segs


def transcribe_gpu(src: Path, duration: float, *, model: str, language: str = "", offset: float = 0.0,
                   on_progress: Callable[[float], None] | None = None,
                   check_cancel: Callable[[], None] | None = None,
                   on_segments: Callable[[list[dict]], None] | None = None) -> tuple[list[dict], str]:
    """Transkribiert src ab offset auf der GPU. Gibt (Segmente, Sprache) zurück.

    on_segments erhält regelmäßig alle bis dahin fertigen Segmente (für den Zwischenstand/Fortsetzen).
    """
    model_path, vad_path = ensure_models(model)
    cmd = [ffmpeg_path(), "-hide_banner", "-nostats", "-loglevel", "error"]
    if offset > 0:
        cmd += ["-ss", f"{offset:.3f}"]
    cmd += ["-i", str(src), "-vn", "-af", build_filter(model_path.name, vad_path.name if vad_path else None, language),
            "-f", "null", "-"]
    proc = subprocess.Popen(cmd, cwd=str(model_path.parent), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
    lines: list[str] = []
    err: list[str] = []
    t = threading.Thread(target=lambda: err.extend(proc.stderr or []), daemon=True)
    t.start()
    last_emit = time.monotonic()
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            lines.append(line)
            if check_cancel:
                check_cancel()
            try:
                end = float(json.loads(line).get("end", 0)) / 1000 + offset
            except (ValueError, AttributeError):
                continue
            if on_progress and duration > 0:
                on_progress(min(1.0, end / duration))
            if on_segments and time.monotonic() - last_emit > 20:
                words, _ = parse_lines(lines, offset)
                segs = group_segments(words)
                on_segments(segs[:-1])  # letzter Satz ist evtl. noch unvollständig
                last_emit = time.monotonic()
        rc = proc.wait()
    except BaseException:
        proc.kill()
        proc.wait()
        raise
    t.join(timeout=2)
    if rc != 0:
        msg = "".join(err[-20:]).strip()
        raise ClipError(ErrorCode.TRANSCRIBE_FAILED, "GPU-Transkription fehlgeschlagen.",
                        "Grafiktreiber aktualisieren oder in den Einstellungen „Genau (CPU)“ wählen.",
                        detail=msg[-1500:] or f"ffmpeg exit {rc}")
    words, lang = parse_lines(lines, offset)
    return group_segments(words), lang
