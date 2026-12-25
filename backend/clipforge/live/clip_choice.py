"""Aus den frisch geholten Clips eines Kanals die lustigsten vorschlagen, andere weglassen."""
from __future__ import annotations

import logging
import statistics
import threading
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from sqlmodel import Session, select

from ..analysis import clip_quality
from ..core.config import get_settings
from ..core.paths import project_dir
from ..db.models import Clip, Project, Watch
from ..db.session import session_scope
from ..jobs.manager import manager
from ..publish import headline
from . import waiting
from .clip_feed import DAY

log = logging.getLogger("clipforge.clip_choice")
PATIENCE = timedelta(hours=2)  # danach zählt ein hängender Import nicht mehr als „in Arbeit“
REFERENCE = 40  # so viele zuletzt geholte Clips bestimmen den üblichen Pegel eines Kanals
_lock = threading.Lock()  # zwei Analysen können gleichzeitig fertig werden


def used(w: Watch, now: datetime, s: Session) -> int:
    """Clips der letzten 24 Stunden, die das Tageskontingent verbrauchen: vorgeschlagene, nicht nur geprüfte."""
    n = 0
    for x in w.seen_clips:
        if now - datetime.fromisoformat(x["picked_at"]) >= DAY or x.get("extra") or x.get("state", "chosen") != "chosen":
            continue
        p = s.get(Project, x["project_id"])
        n += not (p and p.status == "error")  # fehlgeschlagene Importe verbrauchen nichts
    return n


def pending(w: Watch) -> list[dict]:
    return [x for x in w.seen_clips if x.get("state") == "checking"]


def settle(watch_id: str) -> list[str]:
    """Sind alle geholten Clips bewertet, die besten übernehmen. → Projekt-IDs der übernommenen Clips"""
    now = datetime.now(UTC)
    exports: list[tuple[str, dict]] = []
    chosen: list[str] = []
    with _lock, session_scope() as s:
        w = s.get(Watch, watch_id)
        if not w or not pending(w):
            return []
        seen = [dict(x) for x in w.seen_clips]
        peaks = [v for x in seen[-REFERENCE:] if (v := clip_quality.peak(get_settings().projects_dir / x["project_id"])) is not None]
        usual = statistics.median(peaks) if len(peaks) >= 3 else None
        rated: list[tuple[float, dict, Project, Clip, dict]] = []
        for x in (x for x in seen if x.get("state") == "checking"):
            p = s.get(Project, x["project_id"])
            c = s.exec(select(Clip).where(Clip.project_id == p.id)).first() if p else None
            if p and p.status == "analyzed" and c:
                r = clip_quality.rate(project_dir(p.id), p.duration, x.get("echoes", 0), usual, p.meta.get("scene_titles"))
                rated.append((r["score"], x, p, c, r))
            elif not p or p.status == "error" or now - datetime.fromisoformat(x["picked_at"]) > PATIENCE:
                x["state"] = "failed"
            else:
                return []  # noch nicht alle bewertet
        free = 1 if any(x.get("extra") for _, x, *_ in rated) else w.clips_per_day - used(w, now, s)
        for _, x, p, c, r in sorted(rated, key=lambda t: -t[0]):
            take = r["keep"] and free > 0
            free -= take
            x["state"], x["score"] = "chosen" if take else "weak", r["score"]
            p.meta = {**p.meta, "choice": {k: r[k] for k in ("score", "reasons", "parts")}, "echoes": x.get("echoes", 0)}
            s.add(p)
            log.info("Clip-Auswahl %s: %s %.0f Punkte (%s) → %s", w.channel, x["slug"], r["score"],
                     ", ".join(r["reasons"]) or "nichts Auffälliges", "übernommen" if take else "weggelassen")
            if not take:
                continue
            chosen.append(p.id)
            if (r["start"], r["end"]) != (0.0, p.duration) and c.origin == "auto":
                c.start, c.end = r["start"], min(r["end"], c.end)
                s.add(c)
            settings = {**(w.export_settings or {}), "headline": headline.suggest(
                p.meta.get("scene_titles", [p.title]), clip_quality.segments(project_dir(p.id)), w.channel, c.start, c.end)}
            if w.review:
                waiting.hold(s, c, settings)
            else:
                exports.append((p.id, {"top_n": 1, "min_virality": 0, "settings": settings}))
        w.seen_clips = seen
        s.add(w)
        s.commit()
    if exports:
        from ..jobs.handlers import auto_export

        for pid, cfg in exports:
            auto_export(SimpleNamespace(submit=lambda kind, payload, ref_id="", pid=pid: manager.submit_threadsafe(kind, pid, payload, ref_id)),
                        pid, cfg)
    return chosen
