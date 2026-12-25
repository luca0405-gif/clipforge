"""Untertitel-Text im Editor prüfen und korrigieren – der Export nutzt dann genau diesen Text."""
import json

from conftest import wait_job

from clipforge.core.config import get_settings


def test_prepare_edit_and_export_uses_edited_text(client, sample_video, monkeypatch):
    r = client.post("/api/projects", json={"url": str(sample_video), "auto_analyze": False})
    pid = r.json()["id"]
    wait_job(client, lambda js: any(j["kind"] == "ingest" and j["status"] in ("done", "error") for j in js))
    # Schnelles GPU-Transkript (falscher Text) – die genaue CPU-Fassung wird simuliert
    words = [{"start": 30 + i * 0.5, "end": 30.4 + i * 0.5, "word": f" {w}", "p": 0.4}
             for i, w in enumerate("Ja Tjini ja ja".split())]
    tdir = get_settings().projects_dir / pid
    (tdir / "transcript.json").write_text(json.dumps({"device": "vulkan", "language": "de", "segments": [
        {"start": 30, "end": 32, "text": "Ja Tjini ja ja", "words": words}]}))
    precise = [{"start": 30 + i * 0.5, "end": 30.4 + i * 0.5, "word": f" {w}", "p": 0.9}
               for i, w in enumerate("Der Kapitän wird abgelöst".split())]

    def fake_transcribe(src, dur, **kw):
        assert kw["device"] == "cpu" and kw["language"] == "de" and kw["precise"]
        # Zeiten relativ zum ausgeschnittenen Bereich (Clipstart - 1 s Puffer)
        return {"segments": [{"start": 1.5, "end": 3.5, "text": "x",
                              "words": [{**w, "start": w["start"] - 28.5, "end": w["end"] - 28.5} for w in precise]}]}

    monkeypatch.setattr("clipforge.render.pipeline.transcribe", fake_transcribe)
    clip = client.post(f"/api/projects/{pid}/clips", json={"title": "T", "start": 29.5, "end": 33.0}).json()
    assert client.get(f"/api/clips/{clip['id']}/captions").json()["segments"] is None

    job = client.post(f"/api/clips/{clip['id']}/captions/prepare")
    assert job.status_code == 202
    wait_job(client, lambda js: any(j["kind"] == "captions" and j["status"] in ("done", "error") for j in js))
    cap = client.get(f"/api/clips/{clip['id']}/captions").json()
    assert cap["segments"][0]["text"] == "Der Kapitän wird abgelöst" and not cap["edited"]

    # Korrigieren: ein Wort ändern, eins löschen
    seg = cap["segments"][0]
    seg["words"][1]["word"] = " Käpt'n"
    seg["words"][2]["word"] = ""
    saved = client.put(f"/api/clips/{clip['id']}/captions", json={"segments": [seg]}).json()
    assert saved["edited"] and saved["segments"][0]["text"] == "Der Käpt'n abgelöst"

    r = client.post(f"/api/clips/{clip['id']}/export", json={"aspect": "9:16", "layout": "blur", "captions": "glass",
                                                           "quality": "fast"})
    eid = r.json()["id"]
    wait_job(client, lambda js: any(j["kind"] == "render" and j["status"] in ("done", "error") for j in js), 300)
    ex = next(e for e in client.get("/api/exports").json() if e["id"] == eid)
    assert ex["status"] == "done", ex
    srt = open(ex["srt_path"], encoding="utf-8").read()
    assert "Käpt'n" in srt and "Tjini" not in srt and "wird" not in srt

    # Clip verlängert → gespeicherter Text passt nicht mehr
    client.patch(f"/api/clips/{clip['id']}", json={"end": 40.0})
    assert client.get(f"/api/clips/{clip['id']}/captions").json()["segments"] is None
    assert client.delete(f"/api/clips/{clip['id']}/captions").status_code == 204


def test_split_words_and_cap_long_words():
    from clipforge.render.pipeline import _split_words, cap_word_times

    words = _split_words([{"start": 1.0, "end": 2.0, "word": " ich bin", "p": 0.5}])
    assert [w["word"] for w in words] == [" ich", " bin"] and words[0]["end"] == words[1]["start"]
    segs = cap_word_times([{"start": 12.7, "end": 20.2, "words": [{"start": 12.7, "end": 20.2, "word": " bin"}]}])
    assert segs[0]["words"][0]["end"] < 14 and segs[0]["end"] == segs[0]["words"][0]["end"]


def test_default_style_is_impact_bounce():
    from pathlib import Path

    from clipforge.api.schemas import ExportRequest
    from clipforge.render.captions import DEFAULT_STYLE, STYLES

    req = ExportRequest()
    assert req.captions == DEFAULT_STYLE == next(iter(STYLES)) and req.word_anim == "auto"
    assert (STYLES[req.captions].label, STYLES[req.captions].animation) == ("Impact", "bounce")
    store = Path(__file__).parents[2] / "frontend/src/features/editor/store.ts"
    assert f'captions: "{DEFAULT_STYLE}"' in store.read_text(encoding="utf-8")
