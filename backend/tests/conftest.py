from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="session")
def sample_video(tmp_path_factory) -> Path:
    """60 s 1080p-Testvideo mit drei lauten Passagen (bei 15 s, 32 s, 48 s)."""
    d = tmp_path_factory.mktemp("media")
    out = d / "sample.mkv"
    vol = "volume='if(between(t,14,18)+between(t,31,35)+between(t,47,50),1.0,0.05)':eval=frame"
    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=60",
        "-f", "lavfi", "-i", "sine=f=440:d=60:sample_rate=48000",
        "-af", vol, "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(out),
    ], check=True)
    return out


@pytest.fixture()
def client(tmp_path, monkeypatch):
    from clipforge.core.config import Settings, reset_settings
    from clipforge.db.session import reset_engine

    monkeypatch.setenv("CLIPFORGE_NO_BROWSER", "1")
    monkeypatch.setenv("CLIPFORGE_NO_BACKGROUND", "1")
    reset_settings(Settings(data_dir=tmp_path / "data", ai_metadata="local", audio_events=False))
    reset_engine()
    import clipforge.api.routes as routes
    import clipforge.jobs.manager as jm
    import clipforge.live.watcher as watcher
    import clipforge.main as main
    from clipforge.jobs.manager import JobManager

    fresh = JobManager()
    monkeypatch.setattr(jm, "manager", fresh)
    monkeypatch.setattr(routes, "manager", fresh)
    monkeypatch.setattr(main, "manager", fresh)
    monkeypatch.setattr(watcher, "manager", fresh)
    with TestClient(main.create_app()) as c:
        yield c
    reset_engine()
    reset_settings(None)


def wait_job(client, predicate, timeout=180):
    t0 = time.time()
    while time.time() - t0 < timeout:
        jobs = client.get("/api/jobs").json()
        if predicate(jobs):
            return jobs
        time.sleep(0.3)
    raise AssertionError(f"Timeout. Jobs: {json.dumps(client.get('/api/jobs').json(), indent=1)[:3000]}")
