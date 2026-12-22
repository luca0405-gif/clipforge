import pytest

from clipforge.analysis.virality import WEIGHTS
from clipforge.core.errors import ClipError
from clipforge.db.models import Clip, Export, Project
from clipforge.db.session import session_scope
from clipforge.live import watcher
from clipforge.publish.metadata import local_post


def test_normalize_channel():
    assert watcher.normalize_channel("https://www.twitch.tv/Some_Streamer") == "some_streamer"
    assert watcher.normalize_channel("@abc_123") == "abc_123"
    with pytest.raises(ClipError):
        watcher.normalize_channel("x y")


def test_watch_flow_live_to_vod(client, monkeypatch):
    w = client.post("/api/watches", json={"channel": "twitch.tv/teststreamer", "top_n": 2}).json()
    assert w["channel"] == "teststreamer"
    assert client.post("/api/watches", json={"channel": "teststreamer"}).status_code == 409
    state = {"live": True}
    monkeypatch.setattr(watcher, "check_live", lambda ch: {"live": state["live"], "title": "Turnier"})
    monkeypatch.setattr(watcher, "latest_vod", lambda ch: {"id": "123456", "url": "https://www.twitch.tv/videos/123456",
                                                           "title": "Turnier VOD"})
    started = []
    monkeypatch.setattr(watcher.manager, "submit", lambda kind, pid="", payload=None, ref_id="": started.append(
        (kind, pid, payload)))
    r = client.post(f"/api/watches/{w['id']}/check").json()
    assert r["status"] == "live" and r["is_live"]
    state["live"] = False
    r = client.post(f"/api/watches/{w['id']}/check").json()
    assert r["status"] == "idle" and r["last_vod_id"] == "123456" and r["last_project_id"]
    kind, pid, payload = started[0]
    assert kind == "ingest" and payload["analyze_options"]["auto_export"]["top_n"] == 2
    # gleiches VOD wird nicht doppelt verarbeitet
    r = client.post(f"/api/watches/{w['id']}/check").json()
    assert len(started) == 1


def test_local_post():
    segs = [{"start": 10, "end": 14, "text": "Das gibt es doch nicht! Der Boss ist einfach umgefallen."},
            {"start": 14, "end": 18, "text": "Boss Boss Kampf war krass."}]
    post = local_post({"title": "Elden Ring Run", "channel": "Streamer", "platform": "twitch",
                       "meta": {"categories": ["Elden Ring"]}}, {"start": 9, "end": 20, "title": "x"}, segs)
    assert post["title"] == "Das gibt es doch nicht!"
    assert "Streamer" in post["hashtags"] and "EldenRing" in post["hashtags"] and "Boss" in post["hashtags"]
    assert all(not h.startswith("#") for h in post["hashtags"])


def test_calibration_learns_from_views(client, monkeypatch):
    """Clips mit starkem Hook laufen real besser → Hook-Gewicht steigt, Korrelation wird besser."""
    import numpy as np

    rng = np.random.default_rng(1)
    with session_scope() as s:
        p = Project(url="x", platform="local", kind="file")
        s.add(p)
        s.commit()
        for i in range(24):
            parts = {k: float(rng.uniform(0.2, 1.0)) for k in ("hook", "intensity", "peak", "payoff", "length")}
            c = Clip(project_id=p.id, start=0, end=20, virality_info={"parts": parts})
            s.add(c)
            s.commit()
            views = int(10 ** (2 + 4 * parts["hook"] + rng.normal(0, 0.2)))
            s.add(Export(clip_id=c.id, project_id=p.id, virality_info={"parts": parts},
                         published=[{"platform": "tiktok", "url": f"https://tiktok.com/@a/video/{i}", "views": views}]))
        s.commit()
    st = client.post("/api/feedback/calibrate").json()
    assert st["calibrated"] and st["samples"] == 24
    w = st["weights"]
    assert w["hook"] / sum(w.values()) > WEIGHTS["hook"] / sum(WEIGHTS.values())
    assert st["correlation_after"] > st["correlation_before"]
    clips = client.get(f"/api/projects/{p.id}/clips").json()
    assert clips[0]["virality"] >= clips[-1]["virality"]


def test_published_link_validation(client):
    with session_scope() as s:
        p = Project(url="y", platform="local", kind="file")
        s.add(p)
        s.commit()
        e = Export(clip_id="c", project_id=p.id)
        s.add(e)
        s.commit()
        eid = e.id
    r = client.post(f"/api/exports/{eid}/published", json={"url": "https://vimeo.com/123"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "UNSUPPORTED_SITE"


def test_settings_secret_masked(client):
    client.put("/api/settings", json={"anthropic_api_key": "sk-ant-test-123456"})
    got = client.get("/api/settings").json()["anthropic_api_key"]
    assert got.endswith("3456") and "sk-ant" not in got
    client.put("/api/settings", json={"anthropic_api_key": got})  # maskierter Wert überschreibt nicht
    from clipforge.core.config import get_settings
    assert get_settings().anthropic_api_key == "sk-ant-test-123456"


@pytest.mark.parametrize("raw, want", [
    ("DaveNite Fortnite Cup", "DaveNite Fortnite Cup"),
    ("STATEMENT GEGEN ANNI THE DUCK!", "STATEMENT GEGEN ANNI THE DUCK!"),
    ("PADEL TURNIER 🎾🎾 HARDYBOYZ 🏆", "PADEL TURNIER HARDYBOYZ"),
    ("Statement zu Panne... - !insta !dna !prime", "Statement zu Panne..."),
    ("Coach ist back!🔥 | Du musst den Käse legen! | !dc", "Coach ist back!"),
    ("d", "Neuer Clip von marli"), ("..", "Neuer Clip von marli"),
])
def test_twitch_clip_keeps_its_title(raw, want):
    post = local_post({"title": raw, "channel": "marli", "platform": "twitch", "kind": "clip",
                       "meta": {"categories": ["Fortnite"]}}, {"start": 0, "end": 5},
                      [{"start": 0, "end": 5, "text": "Digga fuck fuck, was ist das?!"}])
    assert post["title"] == want and post["hashtags"][:2] == ["marli", "Fortnite"] and "Fuck" not in post["hashtags"]
