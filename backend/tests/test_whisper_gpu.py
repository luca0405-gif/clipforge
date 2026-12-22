"""GPU-Transkription über den whisper-Filter von ffmpeg (whisper.cpp/Vulkan).

Der Container hat weder GPU noch ein ffmpeg mit whisper-Filter. Deshalb wird ffmpeg durch ein Skript ersetzt,
das genau das Ausgabeformat des Filters (af_whisper.c, format=json, max_len=1) nachbildet.
"""
from __future__ import annotations

import json
import sys

import pytest

from clipforge.analysis import transcript, whisper_gpu

# Echte Zeilen des Filters: eine JSON-Zeile je Wort, Zeiten in Millisekunden
LINES = [
    {"start": 0, "end": 0, "text": "[", "language": "de"},
    {"start": 120, "end": 480, "text": " Hallo", "language": "de"},
    {"start": 480, "end": 900, "text": " Chat", "language": "de"},
    {"start": 900, "end": 900, "text": ",", "language": "de"},
    {"start": 950, "end": 950, "text": " heute", "language": "de"},
    {"start": 1300, "end": 1700, "text": " zocken", "language": "de"},
    {"start": 1700, "end": 1750, "text": " wir.", "language": "de"},
    {"start": 3500, "end": 3900, "text": " Los", "language": "de"},
    {"start": 3900, "end": 4300, "text": " geht's!", "language": "de"},
]


def test_parse_and_group_words():
    words, lang = whisper_gpu.parse_lines([json.dumps(x) for x in LINES], offset=10.0)
    assert lang == "de"
    assert [w["word"] for w in words] == [" Hallo", " Chat,", " heute", " zocken", " wir.", " Los", " geht's!"]
    assert words[0]["start"] == 10.12
    # Wort mit Dauer 0 bekommt eine kurze Dauer, ragt aber nicht ins nächste Wort
    heute = words[2]
    assert heute["end"] > heute["start"] and heute["end"] <= words[3]["start"]
    segs = whisper_gpu.group_segments(words)
    assert [s["text"] for s in segs] == ["Hallo Chat, heute zocken wir.", "Los geht's!"]
    assert segs[1]["start"] == 13.5 and all("p" in w for w in segs[0]["words"])


def test_filter_string_uses_relative_model_and_vad():
    f = whisper_gpu.build_filter("ggml-large-v3-turbo.bin", "ggml-silero-v5.1.2.bin", "")
    assert "whisper=model=ggml-large-v3-turbo.bin" in f
    assert "language=auto" in f and "max_len=1" in f and "destination=-" in f and "format=json" in f
    assert "vad_model=ggml-silero-v5.1.2.bin" in f
    assert "vad_model" not in whisper_gpu.build_filter("m.bin", None, "de")


@pytest.fixture()
def fake_ffmpeg(tmp_path, monkeypatch):
    from clipforge.core.config import Settings, reset_settings

    reset_settings(Settings(data_dir=tmp_path / "data", whisper_device="auto"))
    whisper_gpu.filter_available.cache_clear()
    fake = tmp_path / "fake_ffmpeg"
    body = "\n".join(json.dumps(x) for x in LINES)
    fake.write_text(
        f"#!{sys.executable}\nimport sys\n"
        "if '-filters' in sys.argv:\n    print(' ... whisper           A->A       Transcribe audio using whisper.cpp.')\n"
        "    sys.exit(0)\n"
        "ss = float(sys.argv[sys.argv.index('-ss') + 1]) if '-ss' in sys.argv else 0\n"
        "af = sys.argv[sys.argv.index('-af') + 1]\n"
        "assert 'use_gpu=1' in af and 'vad_model' not in af and 'queue=120' in af, af\n"
        f"lines = {body!r}.splitlines()\n"
        "import json\n"
        "for l in lines:\n"
        "    if json.loads(l)['start'] / 1000 >= 0 and ss == 0: print(l, flush=True)\n"
        "if ss: print(json.dumps({'start': 200, 'end': 600, 'text': ' weiter', 'language': 'de'}))\n"
    )
    fake.chmod(0o755)
    monkeypatch.setattr(whisper_gpu, "ffmpeg_path", lambda: str(fake))
    monkeypatch.setattr(transcript, "cuda_available", lambda: False)
    d = whisper_gpu.model_dir()
    (d / "ggml-large-v3-turbo.bin").write_bytes(b"x")
    (d / whisper_gpu.VAD_FILE).write_bytes(b"x")
    yield fake
    whisper_gpu.filter_available.cache_clear()


@pytest.mark.skipif(sys.platform == "win32", reason="Shebang-Skript als Fake-ffmpeg")
def test_auto_picks_vulkan_and_transcribes(fake_ffmpeg, tmp_path):
    assert transcript.pick_model() == ("large-v3-turbo", "vulkan", "int8")
    progress: list[float] = []
    res = transcript.transcribe(tmp_path / "in.mkv", 10.0, on_progress=progress.append,
                                partial=tmp_path / "transcript.partial.json")
    assert res["device"] == "vulkan" and res["language"] == "de"
    assert [s["text"] for s in res["segments"]] == ["Hallo Chat, heute zocken wir.", "Los geht's!"]
    assert progress and progress[-1] == pytest.approx(0.43)
    assert not (tmp_path / "transcript.partial.json").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="Shebang-Skript als Fake-ffmpeg")
def test_vulkan_resumes_from_partial(fake_ffmpeg, tmp_path):
    part = tmp_path / "transcript.partial.json"
    done = [{"start": 0.1, "end": 5.0, "text": "Erster Satz.", "words": []}]
    part.write_text(json.dumps({"language": "de", "model": "large-v3-turbo@vulkan", "segments": done}))
    res = transcript.transcribe(tmp_path / "in.mkv", 60.0, partial=part)
    assert res["segments"][0]["text"] == "Erster Satz."
    assert res["segments"][1]["text"] == "weiter" and res["segments"][1]["start"] == 5.2


@pytest.mark.skipif(sys.platform == "win32", reason="Shebang-Skript als Fake-ffmpeg")
def test_vulkan_failure_falls_back_to_cpu_in_auto(fake_ffmpeg, tmp_path, monkeypatch):
    def boom(*a, **k):
        from clipforge.core.errors import ClipError, ErrorCode

        raise ClipError(ErrorCode.TRANSCRIBE_FAILED, "GPU-Transkription fehlgeschlagen.")

    monkeypatch.setattr(whisper_gpu, "transcribe_gpu", boom)
    loaded = {}

    def fake_load(model, device, compute):
        loaded["args"] = (model, device, compute)
        raise RuntimeError("stop")  # CPU-Weg wurde gewählt – mehr muss der Test nicht prüfen

    monkeypatch.setattr(transcript, "_load", fake_load)
    with pytest.raises(RuntimeError):
        transcript.transcribe(tmp_path / "in.mkv", 10.0)
    assert loaded["args"] == ("large-v3-turbo", "cpu", "int8")


def test_no_whisper_filter_means_cpu(tmp_path, monkeypatch):
    from clipforge.core.config import Settings, reset_settings

    reset_settings(Settings(data_dir=tmp_path / "data"))
    monkeypatch.setattr(transcript, "cuda_available", lambda: False)
    monkeypatch.setattr(whisper_gpu, "filter_available", lambda: False)
    assert transcript.pick_model()[1] == "cpu"


def test_fix_times_spreads_same_start_and_caps_long_words():
    lines = [
        {"start": 1000, "end": 1000, "text": " Der"},
        {"start": 1000, "end": 1000, "text": " Kapitän"},
        {"start": 1000, "end": 1000, "text": " wird"},
        {"start": 2000, "end": 9000, "text": " abgelöst."},
        {"start": 9500, "end": 9800, "text": " Ja"},
    ]
    words, _ = whisper_gpu.parse_lines([json.dumps(x) for x in lines])
    starts = [w["start"] for w in words[:3]]
    assert starts == sorted(starts) and len(set(starts)) == 3 and words[2]["end"] <= 2.0
    assert all(w["end"] > w["start"] for w in words)
    assert words[3]["end"] - words[3]["start"] < 2.0  # 7-s-„Wort“ gekürzt


def test_export_refines_gpu_transcript_on_cpu(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from clipforge.core.config import Settings, reset_settings
    from clipforge.render import pipeline

    reset_settings(Settings(data_dir=tmp_path / "data"))
    pdir = tmp_path / "p"
    pdir.mkdir()
    monkeypatch.setattr(pipeline, "project_dir", lambda pid: pdir)
    gpu = [{"start": 10, "end": 20, "text": "Ja, Tjini.", "words": []}]
    (pdir / "transcript.json").write_text(json.dumps({"device": "vulkan", "language": "de", "segments": gpu}))
    calls = {}

    def fake_range(project, clip, ctx, a, b, *, device=None, language=None, model=None):
        calls["args"] = (device, language, model)
        return [{"start": 10, "end": 12, "text": "Der Kapitän wird abgelöst", "words": []}]

    monkeypatch.setattr(pipeline, "_range_transcript", fake_range)
    proj, clip = SimpleNamespace(id="x", kind="vod", channel=""), SimpleNamespace(id="c", start=10.0, end=20.0)
    segs = pipeline._clip_transcript(proj, clip, None, 0.1, 0.2)
    assert calls["args"] == ("cpu", "de", "large-v3") and segs[0]["text"] == "Der Kapitän wird abgelöst"

    # Scheitert die CPU, bleibt der GPU-Text
    def boom(*a, **k):
        from clipforge.core.errors import ClipError, ErrorCode

        raise ClipError(ErrorCode.TRANSCRIBE_FAILED, "x")

    monkeypatch.setattr(pipeline, "_range_transcript", boom)
    assert pipeline._clip_transcript(proj, clip, None, 0.1, 0.2) == gpu
    # CPU-Transkript wird unverändert genutzt
    (pdir / "transcript.json").write_text(json.dumps({"device": "cpu", "segments": gpu}))
    assert pipeline._clip_transcript(proj, clip, None, 0.1, 0.2) == gpu


def test_export_detects_language_for_old_gpu_transcripts(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from clipforge.core.config import Settings, reset_settings
    from clipforge.render import pipeline

    reset_settings(Settings(data_dir=tmp_path / "data"))
    pdir = tmp_path / "p"
    pdir.mkdir()
    monkeypatch.setattr(pipeline, "project_dir", lambda pid: pdir)
    (pdir / "transcript.json").write_text(json.dumps({"device": "vulkan", "language": "", "segments": []}))
    monkeypatch.setattr(pipeline, "detect_language", lambda src, dur: "de")
    seen = {}
    monkeypatch.setattr(pipeline, "_range_transcript",
                        lambda *a, **k: seen.update(k) or [])
    proj = SimpleNamespace(id="x", url=str(tmp_path / "v.mp4"), duration=762.0, channel="")
    pipeline._clip_transcript(proj, SimpleNamespace(id="c", start=134.0, end=160.0), None, 0.1, 0.2)
    assert seen["language"] == "de"
    assert json.loads((pdir / "transcript.json").read_text())["language"] == "de"


def test_detect_language_runs_on_real_audio(sample_video, tmp_path, monkeypatch):
    """Ohne Modell-Download: _load wird ersetzt, geprüft wird das Ausschneiden der Stellen."""
    from clipforge.core.config import Settings, reset_settings

    reset_settings(Settings(data_dir=tmp_path / "data"))
    got = {}

    class M:
        def detect_language(self, audio, vad_filter, language_detection_segments):
            got["n"], got["seg"] = audio.size, language_detection_segments
            return "de", 0.99, []

    monkeypatch.setattr(transcript, "_load", lambda *a: M())
    assert transcript.detect_language(sample_video, 60.0, samples=3) == "de"
    assert got["seg"] == 3 and got["n"] == 3 * 30 * 16000
