import hashlib
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from sqlmodel import select

from clipforge.core.config import get_settings
from clipforge.core.errors import ClipError, ErrorCode
from clipforge.db.models import Export, TikTokAccount, TikTokSnapshot
from clipforge.db.session import session_scope
from clipforge.social import tiktok

NOW = datetime.now(UTC)


def entry(vid, views, age_days=10, **kw):
    """Eintrag, wie ihn yt-dlp für ein Profil liefert (extract_flat)."""
    return {"id": vid, "url": f"https://www.tiktok.com/@kanal/video/{vid}", "title": "kurz", "description": f"Clip {vid}",
            "timestamp": int((NOW - timedelta(days=age_days)).timestamp()), "duration": 20, "channel": "Mein Kanal",
            "view_count": views, "like_count": views // 10, "comment_count": 2, "repost_count": 3, "save_count": 4,
            "thumbnails": [{"id": "dynamicCover", "url": "https://x/dyn"}, {"id": "cover", "url": "https://x/c"}], **kw}


@pytest.fixture()
def profile(monkeypatch):
    """Ersetzt den Netzabruf von yt-dlp; das Einlesen der Einträge läuft echt."""
    import yt_dlp

    state = {"entries": [], "error": None}

    def extract_info(self, url, **_):
        assert url == "https://www.tiktok.com/@kanal"

        def gen():
            yield from state["entries"]
            if state["error"]:
                raise state["error"]
        return {"entries": gen()}

    monkeypatch.setattr(yt_dlp.YoutubeDL, "extract_info", extract_info)
    return state


def test_normalize_username():
    assert tiktok.normalize_username("https://www.tiktok.com/@Mein.Kanal_1?lang=de") == "mein.kanal_1"
    assert tiktok.normalize_username(" @abc ") == "abc"
    with pytest.raises(ClipError):
        tiktok.normalize_username("a b")


def test_public_profile_and_history(client, profile):
    assert client.get("/api/tiktok/overview").json()["videos"] == []
    profile["entries"] = [entry("1", 1000), entry("2", 3000)]
    r = client.post("/api/tiktok/accounts", json={"username": "@Kanal"})
    assert r.status_code == 201
    assert client.post("/api/tiktok/accounts", json={"username": "kanal"}).status_code == 409
    ov = client.get("/api/tiktok/overview").json()
    assert ov["accounts"][0]["display_name"] == "Mein Kanal" and "access_token" not in ov["accounts"][0]
    v = {x["id"]: x for x in ov["videos"]}["1"]
    assert (v["title"], v["cover_url"], v["views"], v["saves"], v["shares"]) == ("Clip 1", "https://x/c", 1000, 4, 3)
    assert v["engagement"] == 10.5 and v["vs_median"] == 0.5
    # Noch kein Vergleichsstand: Zuwachs ist unbekannt und nicht 0
    assert v["views_24h"] is None and ov["totals"]["views_24h"] is None and ov["daily"] == []

    # Ersten Stand drei Tage zurückdatieren, dann erneut abrufen; Video 3 ist neu erschienen
    with session_scope() as s:
        for x in s.exec(select(TikTokSnapshot)).all():
            x.at = NOW - timedelta(days=3)
            s.add(x)
        s.commit()
    profile["entries"] = [entry("1", 1500), entry("2", 3000), entry("3", 200, age_days=0.5)]
    assert client.post("/api/tiktok/sync").json() == {"accounts": 1, "videos": 3, "failed": 0}
    ov = client.get("/api/tiktok/overview").json()
    by = {x["id"]: x for x in ov["videos"]}
    assert [by[i]["views_24h"] for i in "123"] == [500, 0, 200]
    assert by["1"]["views_7d"] is None  # Aufzeichnung reicht keine 7 Tage zurück
    assert [(d["views"], d["covers_days"]) for d in ov["daily"]] == [(700, 3)]
    assert len(client.get("/api/tiktok/videos/1").json()["history"]) == 2


def test_missing_video_and_partial_list(client, profile):
    from yt_dlp.utils import ExtractorError

    profile["entries"] = [entry("1", 1000), entry("2", 3000)]
    aid = client.post("/api/tiktok/accounts", json={"username": "kanal"}).json()["id"]
    profile["entries"], profile["error"] = [entry("1", 1100)], ExtractorError("kaputt")
    client.post("/api/tiktok/sync")
    by = {x["id"]: x for x in client.get("/api/tiktok/overview").json()["videos"]}
    assert by["1"]["views"] == 1100 and by["2"]["listed"]  # abgebrochene Liste: nichts als gelöscht markieren
    profile["error"] = None
    client.post("/api/tiktok/sync")
    by = {x["id"]: x for x in client.get("/api/tiktok/overview").json()["videos"]}
    assert not by["2"]["listed"] and by["2"]["views"] == 3000
    assert client.delete(f"/api/tiktok/accounts/{aid}").status_code == 204
    assert client.get("/api/tiktok/overview").json()["videos"] == []


def test_unreadable_profile_is_not_saved(client, profile):
    from yt_dlp.utils import ExtractorError

    profile["error"] = ExtractorError("Unable to extract secondary user ID")
    r = client.post("/api/tiktok/accounts", json={"username": "kanal"})
    assert r.status_code == 400 and "@kanal" in r.json()["error"]["message"]
    assert client.get("/api/tiktok/overview").json()["accounts"] == []


def test_links_clip_from_library(client, profile):
    with session_scope() as s:
        s.add(Export(clip_id="c", project_id="p", title="Boss", virality=81,
                     published=[{"platform": "tiktok", "url": "https://www.tiktok.com/@kanal/video/1?x=1"}]))
        s.commit()
    profile["entries"] = [entry("1", 1000), entry("2", 1000)]
    client.post("/api/tiktok/accounts", json={"username": "kanal"})
    by = {x["id"]: x for x in client.get("/api/tiktok/overview").json()["videos"]}
    assert by["1"]["clip"]["virality"] == 81 and by["2"]["clip"] is None


def test_dashboard_may_read_but_nothing_else(client):
    h = {"Origin": "http://127.0.0.1:8000"}
    assert client.get("/api/tiktok/overview", headers=h).headers["access-control-allow-origin"] == h["Origin"]
    assert "access-control-allow-origin" not in client.get("/api/settings", headers=h).headers
    assert "access-control-allow-origin" not in client.get("/api/tiktok/overview",
                                                           headers={"Origin": "https://fremd.example"}).headers


def test_official_login(client, profile, monkeypatch):
    profile["entries"] = [entry("1", 900)]
    client.post("/api/tiktok/accounts", json={"username": "kanal"})  # vorher öffentlich verfolgt
    assert client.post("/api/tiktok/login").status_code == 409  # ohne Schlüssel
    s = client.put("/api/settings", json={"tiktok_client_key": "key", "tiktok_client_secret": "geheim1234"}).json()
    assert s["tiktok_client_secret"] == "••••1234"
    client.put("/api/settings", json=s)
    assert get_settings().tiktok_client_secret == "geheim1234"

    calls = []

    def http(url, *, form=None, body=None, token=""):
        calls.append((url, form, body, token))
        if "/oauth/token/" in url:
            n = sum("/oauth/token/" in c[0] for c in calls)
            return {"open_id": "oid", "scope": "user.info.basic,video.list", "access_token": f"t{n}",
                    "refresh_token": f"r{n}", "expires_in": 86400}
        if "/user/info/" in url:
            return {"data": {"user": {"display_name": "Luca", "avatar_url": "https://x/a"}}}
        if "/video/list/" in url:
            vid = "2" if body.get("cursor") else "1"
            return {"data": {"videos": [{"id": vid, "video_description": f"V{vid}", "create_time": 1700000000,
                                         "share_url": f"https://www.tiktok.com/@kanal/video/{vid}?utm=1",
                                         "duration": 12, "view_count": 1000, "like_count": 50, "comment_count": 1,
                                         "share_count": 1}], "cursor": 99, "has_more": vid == "1"}}
        return {}

    monkeypatch.setattr(tiktok, "_http", http)
    q = {k: v[0] for k, v in parse_qs(urlparse(client.post("/api/tiktok/login").json()["url"]).query).items()}
    assert q["redirect_uri"] == "http://127.0.0.1:8765/api/tiktok/callback/"
    bad = client.get("/api/tiktok/callback/", params={"code": "c", "state": "falsch"}, follow_redirects=False)
    assert "error=" in bad.headers["location"]
    ok = client.get("/api/tiktok/callback/", params={"code": "c", "state": q["state"]}, follow_redirects=False)
    assert ok.headers["location"] == "/tiktok?connected=1"
    verifier = calls[0][1]["code_verifier"]
    assert q["code_challenge"] == hashlib.sha256(verifier.encode()).hexdigest()
    # gleicher Kanal: das öffentliche Konto geht im angemeldeten auf, der Verlauf bleibt
    ov = client.get("/api/tiktok/overview").json()
    assert [(a["source"], a["username"], a["display_name"]) for a in ov["accounts"]] == [("api", "kanal", "Luca")]
    assert {v["id"] for v in ov["videos"]} == {"1", "2"}
    assert len(client.get("/api/tiktok/videos/1").json()["history"]) == 2

    # abgelaufener Token wird erneuert, der neue Refresh-Token gespeichert
    with session_scope() as ses:
        a = ses.exec(select(TikTokAccount)).one()
        a.token_expires_at = NOW - timedelta(hours=1)
        ses.add(a)
        ses.commit()
    client.post("/api/tiktok/sync")
    with session_scope() as ses:
        a = ses.exec(select(TikTokAccount)).one()
        assert (a.access_token, a.refresh_token) == ("t2", "r2")
    client.delete(f"/api/tiktok/accounts/{ov['accounts'][0]['id']}")
    assert calls[-1][0].endswith("/oauth/revoke/") and calls[-1][1]["token"] == "t2"


def test_login_from_dashboard_returns_to_connect_page(client, monkeypatch):
    client.put("/api/settings", json={"tiktok_client_key": "key", "tiktok_client_secret": "geheim1234"})
    monkeypatch.setattr(tiktok, "finish_login", lambda code, state: "a")
    monkeypatch.setattr(tiktok, "sync_account", lambda _: None)
    for params, end in (({"code": "c"}, "connected=1"), ({"error": "access_denied"}, "error=")):
        url = client.post("/api/tiktok/login", json={"upload": True, "dashboard": True}).json()["url"]
        q = parse_qs(urlparse(url).query)
        assert q["scope"] == ["user.info.basic,video.list,video.upload"]
        r = client.get("/api/tiktok/callback/", params={**params, "state": q["state"][0]}, follow_redirects=False)
        assert r.headers["location"].startswith(f"/tiktok/verbinden?{end}")


def test_failed_sync_is_shown_on_account(client, profile, monkeypatch):
    profile["entries"] = [entry("1", 900)]
    client.post("/api/tiktok/accounts", json={"username": "kanal"})

    def boom(_):
        raise ClipError(ErrorCode.RATE_LIMITED, "Zu viele Anfragen.")

    monkeypatch.setattr(tiktok, "fetch_public", boom)
    assert client.post("/api/tiktok/sync").json()["failed"] == 1
    ov = client.get("/api/tiktok/overview").json()
    assert ov["accounts"][0]["error"] == "Zu viele Anfragen." and ov["videos"][0]["views"] == 900


def test_http_error_mapping(monkeypatch):
    import io
    import urllib.error

    def fail(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 401, "x", {}, io.BytesIO(
            b'{"data":{},"error":{"code":"access_token_invalid","message":"nope","log_id":"1"}}'))

    monkeypatch.setattr(tiktok.urllib.request, "urlopen", fail)
    with pytest.raises(ClipError) as e:
        tiktok._http("https://open.tiktokapis.com/v2/user/info/", token="t")
    assert e.value.code == ErrorCode.LOGIN_REQUIRED
