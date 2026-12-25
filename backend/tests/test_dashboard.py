from clipforge.api.dashboard import dashboard_origins, frame_policy
from clipforge.core.config import get_settings
from clipforge.db.models import Export, Job, Project, TikTokAccount, TikTokVideo, Watch
from clipforge.db.session import session_scope

H = {"Origin": "http://127.0.0.1:8000"}


def test_summary_empty(client):
    d = client.get("/api/dashboard/summary").json()
    assert d["projects"] == d["clips_done"] == 0 and d["jobs"] == d["top_clips"] == []
    assert d["connections"]["tiktok"] == d["connections"]["twitch"] == []


def test_summary(client):
    with session_scope() as s:
        s.add(Project(id="p", channel="kanal", meta={"clip_created_at": "2026-12-22T19:00:00+00:00"}, url="x", platform="twitch", kind="vod", title="Stream"))
        s.add(Export(id="a", clip_id="c", project_id="p", title="Alt", status="done", virality=90.4, thumb_path="t.jpg"))
        s.add(Export(id="b", clip_id="c", project_id="p", title="Neu", status="done", virality=20))
        s.add(Export(id="x", clip_id="c", project_id="p", title="Kaputt", status="error", virality=99))
        s.add(Job(id="j", kind="render", project_id="p", status="running", progress=0.4))
        s.add(Job(id="k", kind="render", project_id="p", status="done"))
        s.add(Watch(channel="kanal", is_live=True))
        s.add(TikTokAccount(id="t", username="luca", access_token="geheim"))
        s.add(TikTokVideo(id="1", account_id="t", views=100))
        s.add(TikTokVideo(id="2", account_id="t", views=50))
        s.commit()
    r = client.get("/api/dashboard/summary", headers=H)
    d = r.json()
    assert r.headers["access-control-allow-origin"] == H["Origin"] and "geheim" not in r.text
    assert d["projects"] == 1 and d["clips_done"] == 2
    assert [c["title"] for c in d["top_clips"]] == ["Alt", "Neu"] and [c["title"] for c in d["latest_clips"]] == ["Neu", "Alt"]
    assert d["top_clips"][0]["thumb_url"] == "http://testserver/api/exports/a/thumb" and d["top_clips"][1]["thumb_url"] == ""
    assert {c["channel"] for c in d["latest_clips"]} == {"kanal"} and d["latest_clips"][0]["clip_created_at"] == "2026-12-22T19:00:00+00:00"
    assert [(j["id"], j["label"], j["project"], j["path"]) for j in d["jobs"]] == [("j", "Export", "Stream", "/p/p")]
    assert d["connections"]["twitch"][0]["is_live"] and d["connections"]["tiktok"][0]["views"] == 150
    assert len(client.get("/api/dashboard/summary?limit=1").json()["top_clips"]) == 1


def test_only_dashboard_may_embed(client, tmp_path, monkeypatch):
    get_settings().dashboard_origins = "http://127.0.0.1:8000/, *, http://a b; script-src *,http://pc.local:8000"
    assert dashboard_origins() == ["http://127.0.0.1:8000", "http://pc.local:8000"]
    assert frame_policy() == "frame-ancestors 'self' http://127.0.0.1:8000 http://pc.local:8000"

    from fastapi.testclient import TestClient

    from clipforge import main

    (tmp_path / "dist" / "assets").mkdir(parents=True)
    (tmp_path / "dist" / "index.html").write_text("<p>ClipForge</p>")
    monkeypatch.setenv("CLIPFORGE_FRONTEND_DIST", str(tmp_path / "dist"))
    c = TestClient(main.create_app())
    for path in ("/", "/library", "/index.html"):
        assert c.get(path).headers["content-security-policy"] == frame_policy()
        assert c.get(path).headers["cache-control"] == "no-cache"  # nach einem Update sofort die neue Oberfläche


def test_ping_is_readable_for_dashboard_only(client):
    assert client.get("/api/ping", headers=H).headers["access-control-allow-origin"] == H["Origin"]
    assert "access-control-allow-origin" not in client.get("/api/ping", headers={"Origin": "https://fremd.example"}).headers
