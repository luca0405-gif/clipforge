"""Score-Begründung, Fortsetzen von Jobs und automatisches Aufräumen."""
from __future__ import annotations

import os
import time
from datetime import UTC, datetime, timedelta

import numpy as np
from conftest import wait_job

from clipforge.core.errors import ClipError, ErrorCode


# ------------------------------------------------------------------------------------- Score-Begründung
def test_factors_sum_to_score_and_explain_reasons():
    from clipforge.analysis.virality import score_clip

    curve = np.full(600, 0.2, dtype=np.float32)
    curve[100:104] = 1.0  # Peak gleich am Anfang des Clips → starker Hook
    segs = [{"start": 100.0, "end": 104.0, "text": "Was?! Hahaha, das gibt's doch nicht!",
             "words": [{"start": 100 + i * 0.3, "end": 100.2 + i * 0.3, "word": w}
                       for i, w in enumerate("Was?! Hahaha, das gibt's doch nicht!".split())]}]
    r = score_clip(100, 125, curve, None, segs)
    pts = sum(f["points"] for f in r["factors"])
    assert abs(pts - r["score"]) < 0.6
    keys = {f["key"]: f for f in r["factors"]}
    assert keys["audience"]["effect"] == "missing" and keys["audience"]["weight"] == 0
    assert keys["hook"]["effect"] == "pro" and keys["hook"]["detail"]
    assert keys["emotion"]["value"] > 0 and "Lach" in keys["emotion"]["detail"]
    assert abs(sum(f["weight"] for f in r["factors"]) - 1) < 0.01
    assert r["summary"].startswith("Treiber")


def test_explain_old_rating_matches_stored_score():
    from clipforge.analysis.virality import explain

    old = {"score": 70.0, "parts": {"hook": 0.9, "intensity": 0.8, "length": 1.0, "payoff": 0.3}}
    info = explain(old, 70.0)
    assert info["factors"] and abs(sum(f["points"] for f in info["factors"]) - 70.0) < 0.6
    assert explain(info) is not info and explain(info)["factors"] == info["factors"]


# ------------------------------------------------------------------------------------------ Fortsetzen
def test_resume_failed_job_continues_from_checkpoint(client, tmp_path):
    import clipforge.api.routes as routes

    mgr = routes.manager
    marker = tmp_path / "step1.done"
    calls: list[int] = []

    def flaky(ctx):
        calls.append(ctx.attempt)
        if not marker.exists():
            marker.write_text("ok")  # Checkpoint von Schritt 1
            raise ClipError(ErrorCode.INTERNAL, "Schritt 2 fehlgeschlagen")
        return {"resumed_from_checkpoint": ctx.attempt > 0}

    mgr.register("flaky", flaky)
    job = mgr.submit("flaky", "", {})
    wait_job(client, lambda js: any(j["id"] == job.id and j["status"] == "error" for j in js), 20)
    r = client.post(f"/api/jobs/{job.id}/resume")
    assert r.status_code == 200, r.text
    jobs = wait_job(client, lambda js: any(j["id"] == job.id and j["status"] == "done" for j in js), 20)
    done = next(j for j in jobs if j["id"] == job.id)
    assert done["result"] == {"resumed_from_checkpoint": True} and calls == [0, 1]
    assert client.post(f"/api/jobs/{job.id}/resume").status_code == 409  # fertige Jobs nicht nochmal


def test_transient_error_is_retried_automatically(client, monkeypatch):
    import clipforge.api.routes as routes
    import clipforge.jobs.manager as jm

    monkeypatch.setattr(jm, "RETRY_DELAYS", (0.2, 0.2))
    mgr = routes.manager
    n = {"c": 0}

    def net(ctx):
        n["c"] += 1
        if n["c"] == 1:
            raise ClipError(ErrorCode.NETWORK_ERROR, "Verbindung weg")
        return {"retries": ctx.payload.get("_retries")}

    mgr.register("net", net)
    job = mgr.submit("net", "", {})
    jobs = wait_job(client, lambda js: any(j["id"] == job.id and j["status"] == "done" for j in js), 20)
    assert next(j for j in jobs if j["id"] == job.id)["result"] == {"retries": 1}


def test_interrupted_job_is_resumed_after_restart(tmp_path):
    import asyncio

    from clipforge.core.config import Settings, reset_settings
    from clipforge.db.models import Job
    from clipforge.db.session import reset_engine, session_scope
    from clipforge.jobs.manager import MAX_AUTO_RESUME, JobManager

    reset_settings(Settings(data_dir=tmp_path / "d"))
    reset_engine()
    try:
        with session_scope() as s:
            a = Job(kind="work", status="running", payload={})
            b = Job(kind="work", status="running", payload={"_attempt": MAX_AUTO_RESUME})
            s.add(a)
            s.add(b)
            s.commit()
            ida, idb = a.id, b.id

        async def main():
            m = JobManager()
            m.register("work", lambda ctx: {"attempt": ctx.attempt})
            await m.start()
            for _ in range(100):
                await asyncio.sleep(0.05)
                with session_scope() as s:
                    if s.get(Job, ida).status == "done":
                        break
            await m.stop()

        asyncio.run(main())
        with session_scope() as s:
            ja, jb = s.get(Job, ida), s.get(Job, idb)
            assert ja.status == "done" and ja.result == {"attempt": 1}
            assert jb.status == "error" and "Fortsetzen" in jb.error["hint"]
    finally:
        reset_engine()
        reset_settings(None)


def test_render_checkpoint_helper(tmp_path):
    from clipforge.render.pipeline import _checkpoint

    n = {"c": 0}

    def compute():
        n["c"] += 1
        return {"v": 42}

    assert _checkpoint(tmp_path, "x", {"a": 1}, compute) == {"v": 42}
    assert _checkpoint(tmp_path, "x", {"a": 1}, compute) == {"v": 42} and n["c"] == 1
    assert _checkpoint(tmp_path, "x", {"a": 2}, compute) == {"v": 42} and n["c"] == 2  # andere Eingaben → neu


# ------------------------------------------------------------------------------------------- Aufräumen
def _age(p, hours):
    t = time.time() - hours * 3600
    os.utime(p, (t, t))


def test_cleanup_rules_and_storage_endpoints(client):
    from clipforge.core.config import get_settings
    from clipforge.db.models import Export, Project
    from clipforge.db.session import session_scope

    st = get_settings()
    old = datetime.now(UTC) - timedelta(days=30)
    with session_scope() as s:
        p_old = Project(url="https://youtu.be/aaaaaaaaaaa", platform="youtube", kind="video", title="Alt",
                        status="analyzed", has_proxy=True, has_analysis=True, created_at=old, updated_at=old)
        p_new = Project(url="https://youtu.be/bbbbbbbbbbb", platform="youtube", kind="video", title="Neu",
                        status="analyzed", has_proxy=True, has_analysis=True)
        s.add(p_old)
        s.add(p_new)
        s.commit()
        e = Export(clip_id="c", project_id=p_new.id, status="done")
        s.add(e)
        s.commit()
        pid_old, pid_new, eid = p_old.id, p_new.id, e.id
    for pid in (pid_old, pid_new):
        d = st.projects_dir / pid
        d.mkdir(parents=True)
        (d / "proxy.mp4").write_bytes(b"x" * 5000)
        (d / "analysis.json").write_text("{}")
    part = st.projects_dir / pid_new / "proxy.f137.mp4.part"
    part.write_bytes(b"p" * 3000)
    _age(part, 48)
    fresh_part = st.projects_dir / pid_new / "frisch.part"
    fresh_part.write_bytes(b"p" * 10)
    ed = st.exports_dir / eid
    ed.mkdir(parents=True)
    for n in ("clip.mp4", "thumb.jpg", "out.tmp.mp4", "ckpt_track.json"):
        (ed / n).write_bytes(b"e" * 1000)
    orphan = st.exports_dir / "geloescht"
    orphan.mkdir()
    (orphan / "clip.mp4").write_bytes(b"o" * 700)
    _age(orphan, 5)

    u = client.get("/api/storage").json()
    assert u["sources"] == 10000 and u["reclaimable"] > 0 and u["rules"]["keep_sources_days"] == 14

    dry = client.post("/api/storage/cleanup?dry_run=true").json()
    assert dry["dry_run"] and (st.projects_dir / pid_old / "proxy.mp4").exists()
    paths = {i["path"] for i in dry["items"]}
    assert str(part) in paths and str(fresh_part) not in paths
    assert str(ed / "out.tmp.mp4") in paths and str(ed / "clip.mp4") not in paths
    assert str(orphan) in paths and str(st.projects_dir / pid_new / "proxy.mp4") not in paths

    res = client.post("/api/storage/cleanup").json()
    assert res["freed_bytes"] == dry["freed_bytes"]
    assert not (st.projects_dir / pid_old / "proxy.mp4").exists()
    assert (st.projects_dir / pid_old / "analysis.json").exists()  # Analyse bleibt
    assert (ed / "clip.mp4").exists() and (ed / "thumb.jpg").exists() and not (ed / "out.tmp.mp4").exists()
    assert (st.projects_dir / pid_new / "proxy.mp4").exists() and fresh_part.exists() and not orphan.exists()
    proj = client.get(f"/api/projects/{pid_old}").json()
    assert proj["has_proxy"] is False and proj["meta"].get("source_removed_at")
    assert client.get("/api/storage").json()["last_run"]["count"] == res["count"]


def test_storage_limit_removes_oldest_sources_first(client):
    from clipforge.core.config import get_settings
    from clipforge.db.models import Project
    from clipforge.db.session import session_scope
    from clipforge.system.cleanup import plan

    st = get_settings()
    st.keep_sources_days = 0  # Altersregel aus, nur Limit
    st.storage_limit_gb = 15000 / 1024 ** 3
    ids = []
    with session_scope() as s:
        for i, days in enumerate((1, 9, 4)):
            t = datetime.now(UTC) - timedelta(days=days)
            p = Project(url=f"https://youtu.be/ccccccccc{i}{i}", platform="youtube", kind="video", title=f"P{i}",
                        status="analyzed", has_proxy=True, created_at=t, updated_at=t)
            s.add(p)
            s.commit()
            ids.append(p.id)
    for pid in ids:
        (st.projects_dir / pid).mkdir(parents=True)
        (st.projects_dir / pid / "proxy.mp4").write_bytes(b"x" * 8000)
    rep = plan(dry_run=False)
    gone = [pid for pid in ids if not (st.projects_dir / pid / "proxy.mp4").exists()]
    assert gone == [ids[1], ids[2]] and rep.freed == 16000  # 9 und 4 Tage alt, das jüngste bleibt
