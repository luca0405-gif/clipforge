import json
import subprocess

from conftest import wait_job

from clipforge.core.config import get_settings


def _probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,codec_name",
                          "-show_entries", "format=duration", "-of", "json", path], capture_output=True, text=True)
    return json.loads(out.stdout)


def test_system(client):
    r = client.get("/api/system").json()
    names = {b["name"]: b for b in r["binaries"]}
    assert names["ffmpeg"]["found"] and "libx264" in r["encoders"]


def test_invalid_url_error(client):
    r = client.post("/api/projects", json={"url": "https://vimeo.com/1"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "UNSUPPORTED_SITE"


def test_local_pipeline(client, sample_video):
    r = client.post("/api/projects", json={"url": str(sample_video),
                                           "analyze_options": {"transcribe": False, "target_len": 10, "min_len": 6}})
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    wait_job(client, lambda js: any(j["kind"] == "analyze" and j["status"] in ("done", "error") for j in js))
    jobs = client.get("/api/jobs").json()
    assert all(j["status"] == "done" for j in jobs), jobs
    p = client.get(f"/api/projects/{pid}").json()
    assert p["status"] == "analyzed" and abs(p["duration"] - 60) < 1
    assert client.get(f"/api/projects/{pid}/media").status_code == 200
    rng = client.get(f"/api/projects/{pid}/media", headers={"Range": "bytes=0-99"})
    assert rng.status_code == 206 and len(rng.content) == 100
    audio = client.get(f"/api/projects/{pid}/audio").json()
    assert len(audio["peaks"]) > 1000
    clips = client.get(f"/api/projects/{pid}/clips").json()
    assert len(clips) >= 3
    centers = sorted((c["start"] + c["end"]) / 2 for c in clips)
    for t in (16, 33, 48):
        assert any(abs(c - t) < 8 for c in centers), centers

    # Fake-Transkript für Untertitel
    words = [{"start": 30 + i * 0.5, "end": 30.4 + i * 0.5, "word": w, "p": 1}
             for i, w in enumerate("Das war wirklich ein unglaublicher Moment im Stream heute".split())]
    tdir = get_settings().projects_dir / pid
    (tdir / "transcript.json").write_text(json.dumps({"segments": [
        {"start": 30, "end": 35, "text": " ".join(w["word"] for w in words), "words": words}]}))

    clip = client.post(f"/api/projects/{pid}/clips", json={"title": "Test", "start": 29.5, "end": 36.5}).json()
    cases = [
        {"aspect": "9:16", "layout": "blur", "captions": "glass", "quality": "fast"},
        {"aspect": "9:16", "layout": "track", "captions": "glass", "glass_mode": "light", "quality": "fast"},
        {"aspect": "9:16", "layout": "split", "captions": "bold", "quality": "fast",
         "facecam": {"x": 0.7, "y": 0.0, "w": 0.3, "h": 0.3}},
        {"aspect": "1:1", "layout": "crop", "captions": "karaoke", "quality": "fast", "focus_x": 0.3},
        {"aspect": "16:9", "layout": "fit", "captions": "none", "quality": "max"},
    ]
    eids = []
    for body in cases:
        r = client.post(f"/api/clips/{clip['id']}/export", json=body)
        assert r.status_code == 202, r.text
        eids.append(r.json()["id"])
    wait_job(client, lambda js: all(j["status"] in ("done", "error") for j in js if j["kind"] == "render")
             and sum(1 for j in js if j["kind"] == "render") == len(cases), timeout=600)
    exports = {e["id"]: e for e in client.get("/api/exports").json()}
    expected = [(1080, 1920), (1080, 1920), (1080, 1920), (1080, 1080), (1920, 1080)]
    for eid, (w, h) in zip(eids, expected, strict=True):
        e = exports[eid]
        assert e["status"] == "done", e
        info = _probe(e["path"])
        v = next(s for s in info["streams"] if s["codec_type"] == "video")
        assert (v["width"], v["height"]) == (w, h)
        assert abs(float(info["format"]["duration"]) - 7.0) < 0.2
        assert client.get(f"/api/exports/{eid}/thumb").status_code == 200
