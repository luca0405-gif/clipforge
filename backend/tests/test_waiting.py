"""Wartende Clips: Einstellungen ändern, übernehmen, erstellen."""
import pytest

from clipforge.db.models import Clip, Project, Watch
from clipforge.db.session import session_scope
from clipforge.jobs import handlers
from clipforge.live import waiting


@pytest.fixture
def held(client, monkeypatch):
    submitted = []
    monkeypatch.setattr("clipforge.api.routes.manager.submit",
                        lambda kind, pid, payload, ref_id="": submitted.append(ref_id) or type("J", (), {"id": f"j{len(submitted)}"})())
    with session_scope() as s:
        s.add(Watch(id="w", channel="marli", mode="clips", export_settings={"captions": "beast"}))
        for i in "ab":
            s.add(Project(id=i, channel="marli", url="x", platform="twitch", kind="clip", title=i, duration=20,
                          meta={"watch_id": "w", "clip_created_at": f"2026-12-22T1{'ab'.index(i)}:00:00+00:00"}))
            s.add(Clip(id=f"c{i}", project_id=i, title="roh", post={"title": f"Titel {i}"}, start=0, end=20, origin="auto"))
        s.commit()
        for i in "ab":
            waiting.hold(s, s.get(Clip, f"c{i}"))
        s.commit()
    return submitted


def test_change_apply_and_export(client, held):
    assert [x["title"] for x in client.get("/api/waiting").json()] == ["Titel b", "Titel a"] and not held
    # Einzelnen Clip ändern, dann gemeinsame Vorgabe: Ausschnitt bleibt je Clip
    client.patch("/api/clips/ca", json={"settings": {"captions": "glass", "layout": "crop", "focus_x": 0.2}})
    assert client.put("/api/waiting/settings", json={"settings": {"captions": "none", "layout": "crop", "focus_x": 0.9}, "future": True}).json() == {"updated": 2}
    got = {x["id"]: x["settings"] for x in client.get("/api/waiting").json()}
    assert (got["ca"]["captions"], got["ca"]["focus_x"], got["cb"]["focus_x"]) == ("none", 0.2, 0.5)
    w = client.get("/api/watches").json()[0]["export_settings"]
    assert w["captions"] == "none" and w["focus_x"] == 0.5
    ex = client.post("/api/waiting/export", json={"clip_ids": ["ca"]}).json()
    assert [(e["title"], e["settings"]["captions"], e["settings"]["focus_x"]) for e in ex] == [("Titel a", "none", 0.2)]
    assert held == [ex[0]["id"]] and [x["id"] for x in client.get("/api/waiting").json()] == ["cb"]


def test_editor_export_dismiss_and_hold_again(client, held):
    assert client.post("/api/clips/ca/export", json={"captions": "none"}).json()["title"] == "Titel a"
    assert client.patch("/api/clips/cb", json={"waiting": False}).json()["waiting"] is False
    assert client.get("/api/waiting").json() == []
    # Aussortierte lassen sich zurückholen, schon erstellte gehören nicht dazu
    assert [x["id"] for x in client.get("/api/waiting?removed=true").json()] == ["cb"]
    # Angehaltenen Clip wieder vormerken: Einstellungen des Kanals, falls noch keine eigenen
    c = client.patch("/api/clips/cb", json={"waiting": True}).json()
    assert c["waiting"] and c["settings"]["captions"] == "beast"


def test_facecam_layout_without_area_falls_back(client, held):
    client.patch("/api/clips/ca", json={"settings": {"layout": "split"}})
    assert len(client.post("/api/waiting/export", json={}).json()) == 2


def test_auto_export_starts_job(client, held):
    ctx = type("C", (), {"submit": lambda *a, **k: "job"})()
    with session_scope() as s:
        s.add(Project(id="d", channel="marli", url="x", platform="twitch", kind="clip", title="d", duration=5))
        s.add(Clip(id="cd", project_id="d", start=0, end=5))
        s.commit()
    assert len(handlers.auto_export(ctx, "d", {"top_n": 1, "settings": {}})) == 1


def test_projects_of_sorted_out_clips_are_hidden(client, held):
    def hidden():
        return {p["id"]: p["sorted_out_clip"] for p in client.get("/api/projects").json() if p["sorted_out_clip"]}

    with session_scope() as s:
        for i in "ab":
            s.get(Project, i).status = "analyzed"
        # nie vorgeschlagen, noch in Prüfung, von Hand angelegt, selbst geschnitten
        for i, meta, origin in (("weak", {"watch_id": "w", "choice": {}}, "auto"), ("busy", {"watch_id": "w"}, "auto"),
                                ("own", {}, "auto"), ("cut", {"watch_id": "w", "choice": {}}, "manual")):
            s.add(Project(id=i, url=f"https://clips.twitch.tv/{i}", platform="twitch", kind="clip", status="analyzed", duration=5, meta=meta))
            s.add(Clip(id=f"c{i}", project_id=i, start=0, end=5, origin=origin))
        s.commit()
    assert hidden() == {"weak": "cweak"}
    client.patch("/api/clips/ca", json={"waiting": False})
    client.patch("/api/clips/cb", json={"waiting": False})
    assert hidden() == {"weak": "cweak", "a": "ca", "b": "cb"}
    assert client.get("/api/dashboard/summary").json()["projects"] == 3
    client.post("/api/clips/ca/export", json={"captions": "none"})  # mit Video bleibt es sichtbar
    client.patch("/api/clips/cb", json={"waiting": True})  # zurückgeholt
    client.post("/api/projects", json={"url": "https://clips.twitch.tv/weak"})  # selbst eingefügt
    assert hidden() == {}
