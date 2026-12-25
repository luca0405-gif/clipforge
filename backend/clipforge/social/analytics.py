"""Auswertung der gespeicherten TikTok-Zahlen: Zuwachs, Engagement, Vergleich und Verknüpfung mit ClipForge-Clips."""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from statistics import median

from sqlmodel import Session, col, select

from ..core.errors import ClipError, ErrorCode
from ..db.models import Export, TikTokAccount, TikTokSnapshot, TikTokVideo
from .drafts import can_upload
from .tiktok import METRICS, utc

DAY = timedelta(days=1)


def _iso(d: datetime | None) -> str | None:
    return utc(d).isoformat() if d else None


def account_dict(a: TikTokAccount) -> dict:
    """Ohne Zugangstokens – die verlassen den Server nie."""
    return {"id": a.id, "source": a.source, "username": a.username, "display_name": a.display_name,
            "avatar_url": a.avatar_url, "error": a.error, "synced_at": _iso(a.synced_at),
            "can_upload": can_upload(a)}


def _gain(v: TikTokVideo, snaps: list[TikTokSnapshot], since: datetime) -> int | None:
    """Neue Aufrufe seit `since`; None, solange die Aufzeichnung dafür noch nicht weit genug zurückreicht."""
    if v.views is None:
        return None
    if v.posted_at and utc(v.posted_at) >= since:
        return v.views
    base = [x for x in snaps if utc(x.at) <= since]
    return max(0, v.views - (base[-1].views or 0)) if base else None


def _engagement(v: TikTokVideo) -> float | None:
    if not v.views:
        return None
    return round(100 * sum(getattr(v, k) or 0 for k in ("likes", "comments", "shares")) / v.views, 2)


def _exports_by_video(s: Session) -> dict[str, Export]:
    """TikTok-Video-ID → ClipForge-Export, über die in der Bibliothek eingetragenen Links."""
    out = {}
    for e in s.exec(select(Export)).all():
        for p in e.published or []:
            m = re.search(r"tiktok\.com/.*?/video/(\d+)", p.get("url", ""))
            if m:
                out[m.group(1)] = e
    return out


def _daily(videos: list[TikTokVideo], snaps: dict[str, list[TikTokSnapshot]], days: int, now: datetime) -> list[dict]:
    """Neue Aufrufe pro Kalendertag. Der erste Stand eines Videos zählt nur mit, wenn es danach erst erschienen ist."""
    all_snaps = [x for v in videos for x in snaps[v.id]]
    if not all_snaps:
        return []
    measured = sorted({utc(x.at).astimezone().date() for x in all_snaps})
    start = min(utc(x.at) for x in all_snaps)
    gained: dict = defaultdict(int)
    for v in videos:
        prev = 0 if v.posted_at and utc(v.posted_at) >= start else None
        for x in snaps[v.id]:
            if prev is not None:
                gained[utc(x.at).astimezone().date()] += max(0, (x.views or 0) - prev)
            prev = x.views or 0
    first_shown = now.astimezone().date() - timedelta(days=days - 1)
    out = []
    for i, d in enumerate(measured):
        if d >= first_shown and (i or gained[d]):
            # War der PC zwischendurch aus, steckt der Zuwachs mehrerer Tage in diesem Wert
            out.append({"date": d.isoformat(), "views": gained[d],
                        "covers_days": (d - measured[i - 1]).days if i else 1})
    return out


def video_dict(v: TikTokVideo, snaps: list[TikTokSnapshot], med: float | None, export: Export | None,
               now: datetime) -> dict:
    return {"id": v.id, "account_id": v.account_id, "title": v.title, "url": v.url, "cover_url": v.cover_url,
            "duration": v.duration, "posted_at": _iso(v.posted_at), "updated_at": _iso(v.updated_at),
            "listed": v.listed, **{k: getattr(v, k) for k in METRICS},
            "views_24h": _gain(v, snaps, now - DAY), "views_7d": _gain(v, snaps, now - 7 * DAY),
            "engagement": _engagement(v),
            "vs_median": round(v.views / med, 2) if med and v.views is not None else None,
            "clip": {"export_id": export.id, "project_id": export.project_id, "title": export.title,
                     "virality": export.virality} if export else None}


def _sum(values) -> int | None:
    known = [x for x in values if x is not None]
    return sum(known) if known else None


def _load(s: Session, account: str | None) -> tuple[list[TikTokVideo], dict[str, list[TikTokSnapshot]]]:
    q = select(TikTokVideo).order_by(col(TikTokVideo.posted_at).desc())
    videos = list(s.exec(q.where(TikTokVideo.account_id == account) if account else q).all())
    ids = {v.id for v in videos}
    snaps: dict[str, list[TikTokSnapshot]] = defaultdict(list)
    for x in s.exec(select(TikTokSnapshot).order_by(col(TikTokSnapshot.at))).all():
        if x.video_id in ids:
            snaps[x.video_id].append(x)
    return videos, snaps


def _medians(videos: list[TikTokVideo]) -> dict[str, float]:
    """Median pro Konto, damit ein großes Konto die Videos eines kleinen nicht schlecht aussehen lässt."""
    by_account: dict[str, list[int]] = defaultdict(list)
    for v in videos:
        if v.views is not None:
            by_account[v.account_id].append(v.views)
    return {a: median(x) for a, x in by_account.items()}


def overview(s: Session, account: str | None = None, days: int = 28) -> dict:
    now = datetime.now(UTC)
    accounts = s.exec(select(TikTokAccount).order_by(col(TikTokAccount.created_at))).all()
    if account and account not in {a.id for a in accounts}:
        raise ClipError(ErrorCode.NOT_FOUND, "TikTok-Konto nicht gefunden.")
    videos, snaps = _load(s, account)
    med, exports = _medians(videos), _exports_by_video(s)
    rows = [video_dict(v, snaps[v.id], med.get(v.account_id), exports.get(v.id), now) for v in videos]
    totals = {k: _sum(r[k] for r in rows) for k in (*METRICS, "views_24h", "views_7d")}
    interactions = sum(totals[k] or 0 for k in ("likes", "comments", "shares"))
    synced = [a.synced_at for a in accounts if a.synced_at and account in (None, a.id)]
    first = [x.at for xs in snaps.values() for x in xs[:1]]
    return {"accounts": [account_dict(a) for a in accounts],
            "totals": {**totals, "videos": len(rows),
                       "engagement": round(100 * interactions / totals["views"], 2) if totals["views"] else None},
            "daily": _daily(videos, snaps, days, now), "videos": rows,
            "tracking_since": _iso(min(first, key=utc)) if first else None,
            "synced_at": _iso(max(synced, key=utc)) if synced else None}


def video_detail(s: Session, video_id: str) -> dict:
    v = s.get(TikTokVideo, video_id)
    if not v:
        raise ClipError(ErrorCode.NOT_FOUND, "TikTok-Video nicht gefunden.")
    videos, snaps = _load(s, v.account_id)
    row = video_dict(v, snaps[v.id], _medians(videos).get(v.account_id), _exports_by_video(s).get(v.id),
                     datetime.now(UTC))
    return {**row, "history": [{"at": _iso(x.at), **{k: getattr(x, k) for k in METRICS}} for x in snaps[v.id]]}
