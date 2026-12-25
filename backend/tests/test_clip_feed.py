import json
import shutil
from datetime import UTC, datetime, timedelta

import pytest
from conftest import wait_job
from sqlmodel import select

from clipforge.analysis import clip_quality
from clipforge.core.errors import ClipError, ErrorCode
from clipforge.core.paths import project_dir
from clipforge.db.models import Clip, Export, Project, TikTokAccount, TikTokDraft, Watch
from clipforge.db.session import session_scope
from clipforge.live import clip_choice, clip_feed, watcher
from clipforge.social import drafts, tiktok

NOW = datetime.now(UTC).replace(microsecond=0)


def entry(slug, minutes_ago, views=0, duration=30):
    """Eintrag, wie ihn yt-dlp für die Clip-Liste eines Kanals liefert (process=False)."""
    return {"_type": "url_transparent", "id": f"id-{slug}", "url": f"https://www.twitch.tv/marli/clip/{slug}",
            "title": f"Titel {slug}", "timestamp": int((NOW - timedelta(minutes=minutes_ago)).timestamp()),
            "view_count": views, "duration": duration}


@pytest.fixture()
def twitch(monkeypatch):
    import yt_dlp

    state = {"24hr": [], "7d": [], "calls": 0}

    def extract_info(self, url, **_):
        state["calls"] += 1
        return {"entries": iter(state[url.rsplit("range=", 1)[1]])}

    monkeypatch.setattr(yt_dlp.YoutubeDL, "extract_info", extract_info)
    return state


@pytest.fixture()
def submitted(client, monkeypatch):
    jobs = []
    monkeypatch.setattr(watcher.manager, "submit",
                        lambda kind, pid="", payload=None, ref_id="": jobs.append((kind, pid, payload)))
    return jobs


def add_account(scopes="user.info.basic,video.list,video.upload"):
    with session_scope() as s:
        a = TikTokAccount(source="api", username="kanal", open_id="o", access_token="t", scopes=scopes,
                          token_expires_at=NOW + timedelta(days=1))
        s.add(a)
        s.commit()
        return a.id


def test_newest_first_regardless_of_views(client, twitch):
    twitch["24hr"] = [entry("viral", 600, 90000), entry("mittel", 300, 50), entry("neu", 5, 0)]
    clips = clip_feed.newest_clips("marli")
    assert [c.slug for c in clips] == ["neu", "mittel", "viral"]
    assert clips[0].url == "https://clips.twitch.tv/neu"
    # Nichts aus den letzten 24 Stunden: keine älteren Clips als Ersatz
    twitch["24hr"], twitch["7d"] = [entry("gestern", 1450)], [entry("alt", 4000)]
    assert clip_feed.newest_clips("marli") == []


def scene(slug, minutes_ago, others, **kw):
    """Ein Clip und weitere Clips anderer Zuschauer von derselben Szene."""
    return [entry(slug, minutes_ago, **kw), *(entry(f"{slug}-{i}", minutes_ago, duration=60) for i in range(others))]


def test_pick_prefers_scenes_many_viewers_clipped(client, twitch):
    twitch["24hr"] = [entry("einzeln", 20, 90000), *scene("lustig", 600, 5), *scene("gut", 60, 3), *scene("jetzt", 1, 6),
                      entry("kurz", 300, duration=3), entry("kurz2", 300, duration=3), entry("kurz3", 300, duration=3)]
    clips = clip_feed.newest_clips("marli")
    # Aufrufe zählen nicht, einzelne Clips fallen weg, die laufende Szene wird noch nicht genommen
    assert [(c.slug, n) for c, n in clip_feed.pick(clips, [], 5)] == [("lustig", 5), ("gut", 3)]
    # Kleiner Kanal: alle kommen in die Prüfung, der Inhalt entscheidet
    assert [c.slug for c, _ in clip_feed.pick([c for c in clips if c.slug in ("einzeln", "gut")], [], 5)] == ["einzeln", "gut"]
    seen = [{"slug": "lustig-2", "created": (NOW - timedelta(minutes=600)).isoformat()}]
    assert [c.slug for c, _ in clip_feed.pick(clips, seen, 5)] == ["gut"]  # dieselbe Szene nicht noch einmal


def test_scenes_named_funny_are_checked_first(client, twitch):
    twitch["24hr"] = [*scene("viele", 600, 6), *scene("b", 300, 5), *(entry(f"x{i}", 700 + 10 * i) for i in range(12)), entry("solo", 60)]
    twitch["24hr"][-1]["title"] = "ich kann nicht mehr 😂"
    clips = clip_feed.newest_clips("marli")
    assert [c.slug for c, _ in clip_feed.pick(clips, [], 3)] == ["viele", "b", "solo"]


def test_stream_title_is_no_scene_name(client, twitch):
    twitch["24hr"] = [entry("a", 60), entry("b", 61), entry("c", 300)]
    for e, title in zip(twitch["24hr"], ("PADEL TURNIER", "Willy klettert", "Padel Turnier"), strict=True):
        e["title"] = title
    clips = clip_feed.newest_clips("sidneyeweka")
    assert clip_feed.scene_titles(clips[0], clips) == ["Willy klettert"]


def test_checks_more_than_needed_and_no_duplicates(client, twitch, submitted):
    twitch["24hr"] = [*scene("a", 600, 5), *scene("b", 60, 4), *scene("c", 90, 3)]
    w = client.post("/api/watches", json={"channel": "marli", "mode": "clips", "clips_per_day": 1}).json()
    r = client.post(f"/api/watches/{w['id']}/check").json()
    assert r["status"] == "idle" and [(x["slug"], x["state"]) for x in r["seen_clips"]] == [("a", "checking"), ("b", "checking"), ("c", "checking")]
    kind, pid, payload = submitted[0]
    assert kind == "ingest" and payload["analyze_options"]["whole_clip"] and payload["analyze_options"]["choose"]
    assert client.get(f"/api/projects/{pid}").json()["url"] == "https://clips.twitch.tv/a"
    calls = twitch["calls"]
    client.post(f"/api/watches/{w['id']}/check")
    assert len(submitted) == 3 and twitch["calls"] == calls  # erst die laufende Prüfung abwarten


def analyzed(pid, loud, text, laughs=0, quiet=0):
    """Ergebnis einer Analyse nachstellen."""
    d = project_dir(pid)
    n = len(loud)
    words = [{"start": quiet + i * (n - quiet) / 60, "end": quiet + i * (n - quiet) / 60 + 0.3, "word": w} for i, w in enumerate((text.split() * 60)[:60])] if text else []
    (d / "audio.json").write_text(json.dumps({"loudness": loud}))
    (d / "transcript.json").write_text(json.dumps({"segments": [{"start": 0, "end": n, "text": text, "words": words}] if text else []}))
    ev = [0.0] * n
    for i in range(laughs):
        ev[2 + 4 * i: 5 + 4 * i] = [0.9] * 3
    (d / "audio_events.json").write_text(json.dumps({"laugh": ev}))
    with session_scope() as s:
        p = s.get(Project, pid)
        p.status, p.duration = "analyzed", n
        s.add(p)
        s.add(Clip(project_id=pid, title=p.title, start=0, end=n, origin="auto"))
        s.commit()


def test_best_clip_is_proposed_and_dull_ones_dropped(client, twitch, submitted):
    twitch["24hr"] = [*scene("still", 600, 8), *scene("spaß", 60, 4)]
    w = client.post("/api/watches", json={"channel": "marli", "mode": "clips", "clips_per_day": 1, "export_settings": {"captions": "beast"}}).json()
    client.post(f"/api/watches/{w['id']}/check")
    still, funny = (j[1] for j in submitted)
    analyzed(still, [-25.0] * 8 + [-80.0] * 14 + [-25.0] * 8, "")
    assert clip_choice.settle(w["id"]) == []  # der andere wird noch geprüft
    analyzed(funny, [-80.0] * 6 + [-28.0] * 20 + [-15.0] * 4, "was war das denn", laughs=5, quiet=6)
    assert clip_choice.settle(w["id"]) == [funny]
    held = client.get("/api/waiting").json()
    assert [(x["project_id"], x["settings"]["layout"], x["settings"]["captions"]) for x in held] == [(funny, "blur", "beast")]
    assert held[0]["reasons"][0] == "4 weitere Clips derselben Szene"
    assert held[0]["duration"] == 24.5  # stiller Anfang abgeschnitten
    assert [x["state"] for x in client.get("/api/watches").json()[0]["seen_clips"]] == ["weak", "chosen"]
    # Kontingent verbraucht, auf Wunsch trotzdem ein weiterer
    twitch["24hr"] += scene("neu", 200, 5)
    client.post(f"/api/watches/{w['id']}/check")
    assert len(submitted) == 2
    client.post(f"/api/watches/{w['id']}/check?extra=true")
    assert len(submitted) == 3
    analyzed(submitted[2][1], [-25.0] * 29 + [-12.0], "das ist so krass gewesen", laughs=4)
    assert clip_choice.settle(w["id"]) == [submitted[2][1]]


def test_failed_import_does_not_block(client, twitch, submitted):
    twitch["24hr"] = [*scene("a", 600, 5), *scene("b", 60, 4)]
    w = client.post("/api/watches", json={"channel": "marli", "mode": "clips"}).json()
    client.post(f"/api/watches/{w['id']}/check")
    with session_scope() as s:
        p = s.get(Project, submitted[0][1])
        p.status = "error"
        s.add(p)
        s.commit()
    analyzed(submitted[1][1], [-25.0] * 29 + [-12.0], "das ist so krass gewesen", laughs=4)
    assert clip_choice.settle(w["id"]) == [submitted[1][1]]


def test_quality(tmp_path):
    def rate(loud, words=60, laugh=0.0, usual=-20.0, start=0, titles=()):
        n = len(loud)
        at = [start + i * (n - start) / max(1, words) for i in range(words)]
        (tmp_path / "audio.json").write_text(json.dumps({"loudness": loud}))
        (tmp_path / "audio_events.json").write_text(json.dumps({"laugh": [laugh] * n}))
        (tmp_path / "transcript.json").write_text(json.dumps({"segments": [
            {"start": a, "end": a + 0.3, "text": "so", "words": [{"start": a, "end": a + 0.3, "word": "so"}]} for a in at]}))
        return clip_quality.rate(tmp_path, n, 5, usual, list(titles))

    assert not rate([-22.0] * 30)["keep"]  # normales Gespräch
    assert rate([-22.0] * 30, laugh=0.6)["keep"]
    assert not rate([-22.0] * 30, laugh=0.3)["keep"]  # viel leises Kichern, aber kein klarer Lacher
    assert not rate([-22.0] * 30, laugh=0.6, words=20)["keep"]  # zu wenig Sprache zum Verstehen
    assert not rate([-22.0] * 30, laugh=0.6, words=2)["keep"]  # Lachen ohne Gespräch
    assert not rate([-17.0] * 25 + [-13.0], words=50)["keep"]  # laut, aber niemand lacht
    named = rate([-22.0] * 30, laugh=0.1, titles=["ich lach mich tot", "x", "JUNGE 😂"])
    assert named["keep"] and "Zuschauer nennen es lustig" in named["reasons"]
    assert "plötzlicher Ausbruch" in rate([-24.0] * 34 + [-14.0], words=44)["reasons"]
    gap = rate([-22.0] * 20 + [-80.0] * 9 + [-22.0] * 20, words=0, laugh=0.5)
    assert not gap["keep"] and "9 s Stille" in gap["reasons"]
    r = rate([-80.0] * 10 + [-22.0] * 20, laugh=0.6, start=10)
    assert (r["keep"], r["start"], r["end"]) == (True, 9.5, 30)
    assert rate([-80.0] * 10 + [-22.0] * 20)["start"] == 0  # leise Sprache ist keine Stille


def test_scheduled_polls_are_throttled_and_errors_shown(client, twitch, submitted, monkeypatch):
    w = client.post("/api/watches", json={"channel": "marli", "mode": "clips"}).json()
    watcher.poll_once(w["id"], True)
    n = twitch["calls"]
    watcher.poll_once(w["id"], True)
    assert twitch["calls"] == n

    def boom(_):
        raise ClipError(ErrorCode.NETWORK_ERROR, "Netzwerkfehler beim Abruf.")

    monkeypatch.setattr(clip_feed, "newest_clips", boom)
    r = client.post(f"/api/watches/{w['id']}/check").json()
    assert r["status"] == "error" and r["error"] == "Netzwerkfehler beim Abruf."


def test_whole_clip_is_cut_and_queued(client, twitch, sample_video, tmp_path, monkeypatch):
    """Clip-Liste → Import → ganzer Clip im Hochformat → Warteschlange. Nur Netz und Whisper sind ersetzt."""
    import subprocess

    import clipforge.jobs.handlers as h
    import clipforge.render.pipeline as pipeline

    src = tmp_path / "twitch.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", "10", "-t", "9", "-i", str(sample_video), "-c:v", "libx264",
                    "-preset", "ultrafast", "-c:a", "aac", str(src)], check=True)
    monkeypatch.setattr(h.ytdlp, "extract_info", lambda ref: {"id": "1", "title": "Titel neu", "channel": "Marli",
                                                              "duration": 9, "width": 1920, "height": 1080, "fps": 30})
    monkeypatch.setattr(h.ytdlp, "download_proxy", lambda ref, d, **_: shutil.copy(src, d / "proxy.mp4"))
    monkeypatch.setattr(pipeline, "resolve_streams", lambda ref, mh: {
        "inputs": [{"url": str(src), "headers": {}, "has_video": True, "has_audio": True, "height": 1080, "width": 1920,
                    "fps": 30, "local": True}], "height": 1080, "width": 1920, "fps": 30, "hdr": False, "hdr_transfer": "", "format": "x"})
    monkeypatch.setattr(h, "transcribe", lambda *_, **__: {"language": "de", "segments": [
        {"start": 1, "end": 3, "text": "Was war das denn bitte?", "words": []}]})
    aid = add_account()
    twitch["24hr"] = scene("neu", 6, 6, duration=9)
    # Das Testvideo hat nur Testtöne und einen Satz; hier geht es um den Ablauf, nicht um die Auswahl
    for limit, value in {"MIN_SCORE": 0, "MIN_LAUGH": 0, "CLEAR_LAUGH": 0, "MIN_TALK": 0, "MAX_GAP": 99, "MAX_QUIET": 1}.items():
        monkeypatch.setattr(clip_quality, limit, value)
    w = client.post("/api/watches", json={"channel": "marli", "mode": "clips", "tiktok_account_id": aid, "export_settings": {
        "layout": "crop", "captions": "none", "quality": "fast"}}).json()
    assert w["review"]
    client.post(f"/api/watches/{w['id']}/check")
    wait_job(client, lambda js: any(j["status"] == "error" or (j["kind"] == "analyze" and j["status"] == "done") for j in js))
    # Erst Einstellungen ansehen: nichts wird von selbst erstellt, der Clip wartet mit den Vorgaben des Kanals
    assert client.get("/api/exports").json() == []
    held = client.get("/api/waiting").json()
    assert [(x["title"], x["channel"], x["settings"]["quality"]) for x in held] == [("Titel neu", "Marli", "fast")], held
    client.patch(f"/api/clips/{held[0]['id']}", json={"settings": {**held[0]["settings"], "layout": "blur", "headline": "Kurzer Test"}})
    assert client.get("/api/dashboard/summary").json()["waiting_clips"][0]["path"] == f"/p/{held[0]['project_id']}?tab=export"
    assert len(client.post("/api/waiting/export", json={}).json()) == 1 and client.get("/api/waiting").json() == []
    wait_job(client, lambda js: any(j["status"] == "error" or (j["kind"] == "render" and j["status"] == "done") for j in js))
    ex = client.get("/api/exports").json()
    assert len(ex) == 1 and ex[0]["status"] == "done", ex[0]["error"]
    assert (ex[0]["width"], ex[0]["height"]) == (1080, 1920) and abs(ex[0]["duration"] - 9) < 0.3
    d = client.get("/api/tiktok/drafts").json()
    assert [(x["status"], x["channel"], x["account"]) for x in d] == [("waiting", "marli", "kanal")]
    assert "Titel neu" in d[0]["text"] and "#" in d[0]["text"]
    # Korrigiert neu exportiert: ersetzt die wartende Fassung
    client.post(f"/api/clips/{ex[0]['clip_id']}/export", json={"layout": "crop", "captions": "none", "quality": "fast"})
    wait_job(client, lambda js: sum(j["kind"] == "render" and j["status"] in ("done", "error") for j in js) == 2)
    assert sorted(x["status"] for x in client.get("/api/tiktok/drafts").json()) == ["discarded", "waiting"]


def test_twitch_clips_always_use_most_precise_captions(client, tmp_path, monkeypatch):
    import json

    import clipforge.render.pipeline as pipeline
    from clipforge.core.paths import project_dir
    from clipforge.db.models import Clip

    used = []
    monkeypatch.setattr(pipeline, "_range_transcript", lambda *a, **kw: used.append(kw["model"]) or ["genau"])
    for kind, model, want in (("clip", "large-v3-turbo", ["genau"]), ("clip", "large-v3", ["da"]), ("vod", "large-v3-turbo", ["da"])):
        p = Project(id=f"{kind}{len(model)}", url="u", platform="twitch", kind=kind)
        (project_dir(p.id) / "transcript.json").write_text(json.dumps(
            {"device": "cpu", "model": model, "language": "de", "segments": ["da"]}))
        assert pipeline._clip_transcript(p, Clip(project_id=p.id, start=0, end=9), None, 0, 1) == want
    assert used == ["large-v3"]


# ------------------------------------------------------------------------------------------------ TikTok-Entwürfe
@pytest.fixture()
def api(client, monkeypatch, tmp_path):
    """TikToks Schnittstelle ersetzt; `status` und `init_error` steuern die Antworten."""
    state = {"inits": [], "puts": [], "status": "SEND_TO_USER_INBOX", "init_error": None}

    def http(url, *, form=None, body=None, token=""):
        if "/inbox/video/init/" in url:
            if state["init_error"]:
                raise state["init_error"]
            state["inits"].append(body["source_info"])
            return {"data": {"publish_id": f"p{len(state['inits'])}", "upload_url": "https://up"}}
        return {"data": {"status": state["status"], "publicaly_available_post_id": [77]}}

    monkeypatch.setattr(tiktok, "_http", http)
    monkeypatch.setattr(drafts, "_put", lambda url, data, start, size: state["puts"].append((start, len(data), size)))
    f = tmp_path / "clip.mp4"
    f.write_bytes(b"x" * 1000)
    state["account"] = add_account()

    def add(name, age_min):
        with session_scope() as s:
            e = Export(clip_id="c", project_id="p", title=name, path=str(f))
            s.add(e)
            s.flush()
            s.add(TikTokDraft(export_id=e.id, account_id=state["account"], title=name,
                              clip_created_at=NOW - timedelta(minutes=age_min)))
            s.commit()

    state["add"] = add
    return state


def states():
    with session_scope() as s:
        return {d.title: d.status for d in s.exec(select(TikTokDraft)).all()}


def test_drafts_newest_first_and_limit(client, api):
    for i in range(7):
        api["add"](f"c{i}", i * 10)
    drafts.tick()
    st = states()
    assert [k for k, v in sorted(st.items()) if v == "processing"] == ["c0", "c1", "c2", "c3", "c4"]
    assert api["inits"][0] == {"source": "FILE_UPLOAD", "video_size": 1000, "chunk_size": 1000, "total_chunk_count": 1}
    drafts.tick()
    assert states()["c0"] == "inbox" and len(api["inits"]) == 5  # Obergrenze: 5 offene Entwürfe
    api["status"] = "PUBLISH_COMPLETE"
    drafts.tick()
    assert states()["c0"] == "posted" and states()["c5"] == "processing"
    pub = next(e for e in client.get("/api/exports").json() if e["title"] == "c0")["published"]
    assert [p["url"] for p in pub] == ["https://www.tiktok.com/@kanal/video/77"]


def test_draft_errors(client, api):
    api["add"]("a", 1)
    api["init_error"] = ClipError(ErrorCode.DOWNLOAD_FAILED, "Nein", detail="spam_risk_too_many_pending_share: x")
    drafts.tick()
    assert states() == {"a": "waiting"}  # TikToks Grenze ist kein Fehler des Clips
    api["init_error"] = ClipError(ErrorCode.LOGIN_REQUIRED, "Anmeldung abgelaufen.")
    drafts.tick()
    d = client.get("/api/tiktok/drafts").json()[0]
    assert d["status"] == "error" and "Anmeldung" in d["error"]
    api["init_error"] = None
    assert client.post(f"/api/tiktok/drafts/{d['id']}/retry").status_code == 204
    assert states() == {"a": "processing"}
    assert client.delete(f"/api/tiktok/drafts/{d['id']}").status_code == 409


def test_old_waiting_draft_expires(client, api):
    api["add"]("alt", 1)
    with session_scope() as s:
        d = s.exec(select(TikTokDraft)).one()
        d.created_at = NOW - timedelta(hours=49)
        s.add(d)
        s.commit()
    drafts.tick()
    assert states() == {"alt": "expired"} and not api["inits"]


def test_chunk_plan_and_transfer(client, api, tmp_path, monkeypatch):
    mb = 1024 * 1024
    assert drafts.chunk_plan(64 * mb) == (64 * mb, 1)
    for size in (65 * mb, 100 * mb, 500 * mb + 7):
        chunk, n = drafts.chunk_plan(size)
        assert n == size // chunk and 5 * mb <= chunk <= 64 * mb and size - (n - 1) * chunk <= 128 * mb
    monkeypatch.setattr(drafts, "chunk_plan", lambda size: (400, size // 400))
    f = tmp_path / "x.mp4"
    f.write_bytes(b"x" * 1000)
    drafts.send(api["account"], f)
    assert api["puts"] == [(0, 400, 1000), (400, 600, 1000)]


def test_only_accounts_with_upload_permission(client):
    aid = add_account("user.info.basic,video.list")
    body = {"channel": "marli", "mode": "clips", "tiktok_account_id": aid}
    assert client.post("/api/watches", json=body).status_code == 409
    client.put("/api/settings", json={"tiktok_client_key": "k", "tiktok_client_secret": "s"})
    assert "video.upload" not in client.post("/api/tiktok/login").json()["url"]
    assert "video.upload" in client.post("/api/tiktok/login", json={"upload": True}).json()["url"]


def test_old_database_is_migrated(tmp_path):
    from sqlalchemy import create_engine

    from clipforge.db.session import _migrate

    e = create_engine(f"sqlite:///{tmp_path / 'alt.db'}")
    with e.begin() as c:
        c.exec_driver_sql("CREATE TABLE watch (id VARCHAR PRIMARY KEY, channel VARCHAR, enabled BOOLEAN)")
        c.exec_driver_sql("INSERT INTO watch VALUES ('w', 'marli', 1)")
    _migrate(e)
    from sqlmodel import Session

    with Session(e) as s:
        assert s.exec(select(Watch.mode, Watch.clips_per_day, Watch.seen_clips)).one() == ("vod", 1, [])


def test_upload_button(client, api, tmp_path):
    f = tmp_path / "fertig.mp4"
    f.write_bytes(b"x" * 500)
    with session_scope() as s:
        done = Export(clip_id="c", project_id="p", title="Fertig", status="done", path=str(f))
        busy = Export(clip_id="c", project_id="p", title="Läuft", status="running")
        public = TikTokAccount(id="nurlesen", source="public", username="x")
        s.add_all([done, busy, public])
        s.commit()
        done_id, busy_id = done.id, busy.id

    def post(export_id, account=api["account"]):
        return client.post("/api/tiktok/drafts", json={"export_id": export_id, "account_id": account})

    assert post("gibtsnicht").status_code == 404
    assert post(busy_id).status_code == 409
    assert post(done_id, "nurlesen").status_code == 409
    assert not states() and not api["inits"]  # abgelehnt heißt: nichts eingereiht, nichts gesendet

    # Netzfehler: derselbe Eintrag wird beim nächsten Klick wieder benutzt
    api["init_error"] = ClipError(ErrorCode.LOGIN_REQUIRED, "Anmeldung abgelaufen.")
    assert post(done_id).status_code == 204 and states() == {"Fertig": "error"}
    api["init_error"] = None
    assert post(done_id).status_code == 204
    rows = client.get("/api/tiktok/drafts?limit=1000").json()
    assert [(r["export_id"], r["status"]) for r in rows] == [(done_id, "processing")]
    assert post(done_id).status_code == 409 and len(api["inits"]) == 1  # Doppelklick sendet nicht zweimal

    api["status"] = "PUBLISH_COMPLETE"
    drafts.tick()
    assert states() == {"Fertig": "posted"}
    assert post(done_id).status_code == 204
    assert sorted(r["status"] for r in client.get("/api/tiktok/drafts").json()) == ["posted", "processing"]


def test_clicked_video_goes_first(client, api):
    for i in range(6):
        api["add"](f"c{i}", i * 10)
    with session_scope() as s:
        last = s.exec(select(TikTokDraft).where(TikTokDraft.title == "c5")).one().id
    drafts.tick(last)
    st = states()
    assert st["c5"] == "processing" and st["c4"] == "waiting"  # nur 5 Plätze, der angeklickte bekommt den ersten
