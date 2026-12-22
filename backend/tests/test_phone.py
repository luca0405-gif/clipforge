"""Beschreibungstext aufs Handy (ntfy)."""
import json

import pytest
from test_clip_feed import api, states  # noqa: F401

from clipforge.core.errors import ClipError, ErrorCode
from clipforge.db.models import TikTokDraft, Watch
from clipforge.db.session import session_scope
from clipforge.social import drafts, phone


def test_post_text():
    tags = ["Marli", "GTA", "shorts", "Fail", "twitch", "clips", "viral"]
    t = phone.post_text("Fallback", {"title": "Was war das?!", "description": "Was war das?! Clip aus dem Stream.",
                                     "hashtags": tags, "source": "lokal"}, "marli", "marliderstreamer")
    assert t == "Was war das?!\n\n🎥 @marliderstreamer\n\n#marli #gta #fail #twitch #clips"
    t = phone.post_text("Titel", {}, "eliasn97", "")
    assert t == "Titel\n\n🎥 twitch.tv/eliasn97\n\n#eliasn97"
    long = phone.post_text("ü" * 3000, {"description": "wort " * 900, "hashtags": tags}, "marli", "x")
    assert len(long.encode()) <= phone.MAX_TEXT and long.endswith("#clips")


@pytest.mark.parametrize("value, want", [("@niklas.wilson", "niklas.wilson"), ("", ""), ("marli", "marli"),
                                         ("https://www.tiktok.com/@marliderstreamer?lang=de", "marliderstreamer")])
def test_handle(value, want):
    assert phone.clean_handle(value) == want


def test_watch_handle(client):
    w = client.post("/api/watches", json={"channel": "marli", "mode": "clips"}).json()
    assert w["tiktok_handle"] == "marliderstreamer"
    assert client.patch(f"/api/watches/{w['id']}", json={"tiktok_handle": "@neu"}).json()["tiktok_handle"] == "neu"
    assert client.patch(f"/api/watches/{w['id']}", json={"tiktok_handle": ""}).json()["tiktok_handle"] == ""
    assert client.patch(f"/api/watches/{w['id']}", json={"tiktok_handle": "kein name!"}).status_code >= 400


def test_text_arrives_when_clip_is_in_inbox(client, api, monkeypatch):  # noqa: F811
    sent = []
    monkeypatch.setattr(phone, "_publish", sent.append)
    assert client.get("/api/tiktok/phone").json()["enabled"] is False
    assert client.post("/api/tiktok/phone/test").status_code == 409
    with session_scope() as s:
        s.add(Watch(channel="marli", tiktok_handle="marliderstreamer"))
        s.commit()
    on = client.put("/api/tiktok/phone", json={"enabled": True}).json()
    assert on["link"].startswith(f"ntfy://ntfy.sh/{on['topic']}") and on["qr"].startswith("data:image/svg")
    assert client.put("/api/tiktok/phone", json={"enabled": True}).json()["topic"] == on["topic"]

    api["add"]("Was war das", 1)
    with session_scope() as s:
        d = s.get(TikTokDraft, client.get("/api/tiktok/drafts").json()[0]["id"])
        d.channel = "marli"
        s.add(d)
        s.commit()
    drafts.tick()
    assert not sent
    drafts.tick()
    drafts.tick()
    assert states() == {"Was war das": "inbox"} and len(sent) == 1
    assert sent[0]["actions"][0]["action"] == "copy"
    row = client.get("/api/tiktok/drafts").json()[0]
    assert sent[0]["actions"][0]["value"] == sent[0]["message"] == row["text"] and "@marliderstreamer" in row["text"]

    assert client.post(f"/api/tiktok/drafts/{row['id']}/phone").status_code == 204 and len(sent) == 2
    client.put("/api/tiktok/phone", json={"enabled": False})
    assert client.post(f"/api/tiktok/drafts/{row['id']}/phone").status_code == 409


def test_failed_push_does_not_hurt_draft(client, api, monkeypatch):  # noqa: F811
    def boom(_):
        raise ClipError(ErrorCode.NETWORK_ERROR, "Der Text kam nicht aufs Handy.")

    monkeypatch.setattr(phone, "_publish", boom)
    client.put("/api/tiktok/phone", json={"enabled": True})
    api["add"]("a", 1)
    drafts.tick()
    drafts.tick()
    d = client.get("/api/tiktok/drafts").json()[0]
    assert d["status"] == "inbox" and "Handy" in d["error"]


def test_message_fits_ntfy(client, monkeypatch):
    client.put("/api/tiktok/phone", json={"enabled": True})
    size = []

    class Ok:
        def __enter__(self): return self
        def __exit__(self, *a): return None

    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout: size.append(json.loads(req.data)) or Ok())
    phone.send_text("T", phone.post_text("ü" * 3000, {}, "marli", "x"))
    assert len(size[0]["message"].encode()) + len(size[0]["actions"][0]["value"].encode()) < 4096
