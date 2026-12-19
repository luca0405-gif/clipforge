"""Fehler aus dem Praxistest auf einem Windows-PC (Dezember 2026)."""
from __future__ import annotations

import numpy as np

from clipforge.analysis.signals import chat_signal, loudness_signal, smooth, transcript_signal


def test_smooth_keeps_length_for_short_clips():
    # Twitch-Clips sind oft < 61 s – das 61-s-Fenster lieferte vorher 61 statt 42 Werte
    for n in (1, 5, 42, 61, 300):
        x = np.random.default_rng(n).random(n).astype(np.float32)
        for win in (3, 10, 61, 301):
            assert smooth(x, win).shape == (n,)
    loud = loudness_signal([-30.0] * 42, 42)
    chat = chat_signal([{"t": 10, "text": "KEKW"}], 42)
    tr = transcript_signal([{"start": 1, "end": 4, "text": "Was?! Nein!"}], 42)
    assert (loud + chat + tr).shape == (42,)


def test_short_video_analysis_scores(tmp_path):
    from clipforge.analysis.scorer import combine

    n = 42
    sig = {"loudness": loudness_signal(list(np.linspace(-40, -10, n)), n), "chat": chat_signal([], n)}
    assert combine(sig).shape == (n,)


def test_whisper_audio_decoding_works_with_installed_pyav(sample_video):
    # faster-whisper 1.2.x ruft av.open(..., metadata_errors=…) – mit PyAV 19 schlug jede Transkription fehl
    from faster_whisper.audio import decode_audio

    audio = decode_audio(str(sample_video), sampling_rate=16000)
    assert audio.size > 16000 * 50


def test_stream_kinds_unknown_codec_is_not_missing(monkeypatch):
    from clipforge.sources import ytdlp

    monkeypatch.setattr(ytdlp, "_probe_http", lambda url, h: (_ for _ in ()).throw(RuntimeError("offline")))
    monkeypatch.setattr("clipforge.sources.media.probe", lambda url: (_ for _ in ()).throw(RuntimeError("offline")))
    # Twitch-Clip: yt-dlp kennt den Codec nicht (None), ein kombiniertes Format → Video und Audio annehmen
    assert ytdlp._stream_kinds({"url": "x", "vcodec": None, "acodec": None, "height": 720}, {}, single=True) == (True, True)
    # explizit „none“ bleibt „fehlt“
    assert ytdlp._stream_kinds({"url": "x", "vcodec": "none", "acodec": "opus"}, {}, single=False) == (False, True)
    assert ytdlp._stream_kinds({"url": "x", "vcodec": "avc1", "acodec": "none"}, {}, single=False) == (True, False)


def test_stream_kinds_probes_when_unknown(sample_video):
    from clipforge.sources import ytdlp

    assert ytdlp._stream_kinds({"url": str(sample_video), "vcodec": None, "acodec": None}, {}, single=True) == (True, True)


def test_certificate_error_is_explained():
    from clipforge.core.errors import ErrorCode
    from clipforge.sources.ytdlp import map_error

    e = map_error(Exception("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer"))
    assert e.code == ErrorCode.CERTIFICATE_ERROR and "Norton" in e.hint


def test_short_twitch_like_clip_imports_and_analyzes(client, tmp_path):
    """42-s-Datei (wie ein Twitch-Clip) durchläuft Import und Analyse ohne Längenfehler."""
    import subprocess

    from conftest import wait_job

    f = tmp_path / "short.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=42",
                    "-f", "lavfi", "-i", "sine=f=330:d=42", "-af", "volume='if(between(t,20,24),1,0.05)':eval=frame",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(f)], check=True)
    r = client.post("/api/projects", json={"url": str(f), "analyze_options": {"transcribe": False, "target_len": 15, "min_len": 6}})
    assert r.status_code == 201, r.text
    jobs = wait_job(client, lambda js: any(j["kind"] == "analyze" and j["status"] in ("done", "error") for j in js))
    an = next(j for j in jobs if j["kind"] == "analyze")
    assert an["status"] == "done", an["error"]
    clips = client.get(f"/api/projects/{r.json()['id']}/clips").json()
    assert clips and all(c["virality_info"]["factors"] for c in clips)


def test_ffmpeg_watchdog_kills_stalled_process(tmp_path, monkeypatch):
    """Hängt ffmpeg (kein Fortschritt mehr), wird es beendet statt die Export-Warteschlange zu blockieren."""
    import sys
    import time

    import pytest

    from clipforge.core.errors import ClipError, ErrorCode
    from clipforge.sources import media

    if sys.platform == "win32":
        pytest.skip("Shell-Skript als ffmpeg-Ersatz nur unter Unix")
    fake = tmp_path / "fake_ffmpeg"
    fake.write_text(f"#!{sys.executable}\nimport time\nprint('out_time_us=1000000', flush=True)\ntime.sleep(60)\n")
    fake.chmod(0o755)
    monkeypatch.setattr(media, "ffmpeg_path", lambda: str(fake))
    t0 = time.monotonic()
    with pytest.raises(ClipError) as ei:
        media.run_ffmpeg([], duration=10, stall_timeout=1.5)
    assert ei.value.code == ErrorCode.RENDER_STALLED and time.monotonic() - t0 < 15


def test_second_start_only_opens_browser(monkeypatch):
    """Doppelklick bei laufendem ClipForge: kein zweiter Server (der Port wäre belegt, Jobs würden doppelt starten)."""
    import clipforge.main as main

    opened = []
    monkeypatch.delenv("CLIPFORGE_NO_BROWSER", raising=False)
    monkeypatch.setattr(main, "already_running", lambda h, p: True)
    monkeypatch.setattr(main.webbrowser, "open", opened.append)
    monkeypatch.setattr("uvicorn.run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("Server gestartet")))
    main.run()
    assert opened == ["http://127.0.0.1:8765"]


def test_already_running_detects_free_port():
    import socket

    from clipforge.main import already_running

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    assert already_running("127.0.0.1", port) is False


def test_ping(client):
    assert client.get("/api/ping").json() == {"app": "clipforge"}
