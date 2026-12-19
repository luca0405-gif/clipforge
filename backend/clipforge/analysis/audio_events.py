"""Reaktionen direkt im Ton erkennen: Lachen, Schreien, Jubel.

Nutzt sherpa-onnx (k2-fsa/sherpa-onnx, Apache-2.0) mit dem AudioSet-Modell CED-mini (Gewichte Apache-2.0) auf der
CPU. Gemessen auf einem Ryzen 5 3600: 762 s Ton in ~10 s. Das Modell (~46 MB) wird beim ersten Mal geladen.
"""
from __future__ import annotations

import hashlib
import logging
import os
import subprocess
import tarfile
import tempfile
import urllib.request
from collections.abc import Callable
from pathlib import Path

import numpy as np

from ..core.config import get_settings
from ..system.binaries import NO_WINDOW, ffmpeg_path

log = logging.getLogger("clipforge.audio_events")

NAME = "sherpa-onnx-ced-mini-audio-tagging-2024-04-19"
URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/audio-tagging-models/{NAME}.tar.bz2"
SHA256 = "bec8bfa0af2c20ec3a9e7c6dd6c92d0fb6e96d6b25370ebe7a48e7283a60a02c"
FILES = ("model.int8.onnx", "class_labels_indices.csv")
SR = 16000
HOP, WINDOW = 2, 3  # Sekunden
MIN_PROB = 0.2  # darunter ist es meist Rauschen
GROUPS = {
    "laugh": {"Laughter", "Giggle", "Snicker", "Belly laugh", "Chuckle, chortle"},
    "scream": {"Shout", "Yell", "Screaming", "Whoop", "Children shouting"},
    "cheer": {"Cheering", "Applause", "Clapping", "Crowd"},
}


def ensure_model(on_stage: Callable[[str], None] | None = None,
                 check_cancel: Callable[[], None] | None = None) -> Path:
    """Modellordner; lädt das Archiv bei Bedarf, prüft die Prüfsumme und entpackt nur die zwei nötigen Dateien."""
    d = get_settings().models_dir / "ced-mini"
    if all((d / f).exists() for f in FILES):
        return d
    d.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=d) as tmp:
        archive = Path(tmp) / "model.tar.bz2"
        h = hashlib.sha256()
        with urllib.request.urlopen(URL, timeout=60) as r, archive.open("wb") as out:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while chunk := r.read(1 << 20):
                if check_cancel:
                    check_cancel()
                h.update(chunk)
                out.write(chunk)
                done += len(chunk)
                if on_stage:
                    mb = f"{done / 1e6:.0f} von {total / 1e6:.0f} MB" if total else f"{done / 1e6:.0f} MB"
                    on_stage(f"Ton-Modell wird einmalig geladen ({mb})")
        if h.hexdigest() != SHA256:
            raise RuntimeError("Prüfsumme des Geräusch-Modells stimmt nicht.")
        with tarfile.open(archive, "r:bz2") as tar:
            for f in FILES:
                src = tar.extractfile(f"{NAME}/{f}")
                if src is None:
                    raise RuntimeError(f"{f} fehlt im Modell-Archiv.")
                part = Path(tmp) / f
                part.write_bytes(src.read())
                part.replace(d / f)
    return d


def group_probs(events: list[tuple[str, float]]) -> dict[str, float]:
    """AudioSet-Klassen → Wahrscheinlichkeit je Gruppe (verwandte Klassen ergänzen sich, höchstens 1)."""
    return {g: min(1.0, sum(p for name, p in events if name in names)) for g, names in GROUPS.items()}


def detect_events(src: Path, duration: float, *, on_progress: Callable[[float], None] | None = None,
                  check_cancel: Callable[[], None] | None = None,
                  on_stage: Callable[[str], None] | None = None) -> dict[str, list[float]]:
    """Wahrscheinlichkeit pro Sekunde für {'laugh', 'scream', 'cheer'}."""
    import sherpa_onnx as so

    d = ensure_model(on_stage, check_cancel)
    if on_stage:
        on_stage("Lachen, Schreie und Jubel werden erkannt")
    tagger = so.AudioTagging(so.AudioTaggingConfig(
        model=so.AudioTaggingModelConfig(ced=str(d / FILES[0]), provider="cpu",
                                         num_threads=max(1, min(4, (os.cpu_count() or 2) // 2))),
        labels=str(d / FILES[1]), top_k=40))
    n = int(np.ceil(duration))
    out = {g: np.zeros(n, dtype=np.float32) for g in GROUPS}
    proc = subprocess.Popen(
        [ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(src), "-vn", "-ac", "1",
         "-ar", str(SR), "-f", "f32le", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    assert proc.stdout
    buf = np.zeros(0, dtype=np.float32)
    t = 0
    try:
        while t < n:
            raw = proc.stdout.read((WINDOW * SR - buf.size) * 4)
            buf = np.concatenate([buf, np.frombuffer(raw[: len(raw) // 4 * 4], dtype=np.float32)])
            if buf.size < SR // 2:
                break
            if check_cancel:
                check_cancel()
            stream = tagger.create_stream()
            stream.accept_waveform(SR, buf)
            for g, p in group_probs([(e.name, e.prob) for e in tagger.compute(stream)]).items():
                if p >= MIN_PROB:
                    out[g][t: t + WINDOW] = np.maximum(out[g][t: t + WINDOW], p)
            if buf.size < WINDOW * SR:
                break
            buf = buf[HOP * SR:]
            t += HOP
            if on_progress:
                on_progress(min(1.0, t / max(n, 1)))
    finally:
        proc.kill()
        proc.stdout.close()
        proc.wait()
    return {g: [round(float(x), 3) for x in v] for g, v in out.items()}


def count_events(values: list[float], start: float, end: float) -> int:
    """Zusammenhängende Reaktionen in einem Bereich zählen."""
    v = np.asarray(values[int(max(0, start)): int(np.ceil(end))], dtype=np.float32) >= MIN_PROB
    return int(v[:1].sum() + (v[1:] & ~v[:-1]).sum()) if v.size else 0
