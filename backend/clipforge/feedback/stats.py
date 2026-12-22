"""Score-Feedback: echte Aufrufe veröffentlichter Clips holen und den Viralitäts-Score daran kalibrieren.

Aufrufe kommen anonym über yt-dlp (YouTube Shorts, TikTok; Instagram braucht Browser-Cookies aus den Einstellungen).
Kalibrierung: Pro Plattform wird die Leistung als Rang der log-Aufrufe ausgedrückt (Kontogröße fällt heraus) und
mit nicht-negativen kleinsten Quadraten auf die Score-Komponenten zurückgeführt. Die gelernten Gewichte werden mit den
Standardgewichten gemischt (je mehr Daten, desto stärker zählen sie) und gelten danach für alle Clips.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import UTC, datetime, timedelta

import numpy as np
from sqlmodel import select

from ..analysis.virality import WEIGHTS, finalize, model_path
from ..core.config import get_settings
from ..core.errors import ClipError, ErrorCode
from ..db.models import Clip, Export
from ..db.session import session_scope
from ..social.tiktok import sync_all

log = logging.getLogger("clipforge.feedback")
MIN_SAMPLES = 6
PRIOR = 15.0  # so viele „virtuelle“ Beispiele stützen die Standardgewichte
PLATFORMS = {"youtube": re.compile(r"(youtube\.com|youtu\.be)"), "tiktok": re.compile(r"tiktok\.com"),
             "instagram": re.compile(r"instagram\.com")}


def detect_platform(url: str) -> str:
    for name, rx in PLATFORMS.items():
        if rx.search(url):
            return name
    raise ClipError(ErrorCode.UNSUPPORTED_SITE, "Nur Links zu YouTube (Shorts), TikTok oder Instagram (Reels).")


def fetch_stats(url: str) -> dict:
    import yt_dlp
    from yt_dlp.utils import DownloadError

    from ..sources.ytdlp import base_opts, map_error

    opts = {**base_opts(), "skip_download": True, "quiet": True, "no_warnings": True}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False, process=False)
    except DownloadError as e:
        raise map_error(e) from e
    if info.get("view_count") is None:
        raise ClipError(ErrorCode.DOWNLOAD_FAILED, "Die Plattform liefert für diesen Beitrag keine Aufrufzahl.",
                        "Bei Instagram in den Einstellungen Browser-Cookies hinterlegen.")
    ts = info.get("timestamp")
    return {"views": int(info["view_count"]), "likes": info.get("like_count"), "comments": info.get("comment_count"),
            "posted_at": datetime.fromtimestamp(ts, UTC).isoformat() if ts else None,
            "fetched_at": datetime.now(UTC).isoformat(), "error": ""}


def refresh_export(export_id: str, max_age_days: int = 60) -> dict:
    with session_scope() as s:
        e = s.get(Export, export_id)
        if not e:
            raise ClipError(ErrorCode.NOT_FOUND, "Export nicht gefunden.")
        pubs = [dict(p) for p in e.published]
    for p in pubs:
        posted = p.get("posted_at")
        if posted and datetime.now(UTC) - datetime.fromisoformat(posted) > timedelta(days=max_age_days) \
                and p.get("views") is not None:
            continue  # alte Beiträge ändern sich kaum noch
        try:
            p.update(fetch_stats(p["url"]))
        except ClipError as err:
            p.update({"error": err.message, "fetched_at": datetime.now(UTC).isoformat()})
    with session_scope() as s:
        e = s.get(Export, export_id)
        e.published = pubs
        s.add(e)
        s.commit()
        s.refresh(e)
        return e.model_dump(mode="json")


# --------------------------------------------------------------------------------------------- Kalibrierung
def _samples() -> list[tuple[str, dict, float]]:
    out = []
    with session_scope() as s:
        for e in s.exec(select(Export)).all():
            parts = (e.virality_info or {}).get("parts")
            if not parts:
                continue
            for p in e.published or []:
                if p.get("views") is not None:
                    out.append((p.get("platform", "?"), parts, float(p["views"])))
    return out


def _spearman(a: np.ndarray, b: np.ndarray) -> float | None:
    if a.size < 3 or np.all(a == a[0]) or np.all(b == b[0]):
        return None
    ra, rb = np.argsort(np.argsort(a)), np.argsort(np.argsort(b))
    return float(np.corrcoef(ra, rb)[0, 1])


def _nnls(X: np.ndarray, y: np.ndarray, iters: int = 4000) -> np.ndarray:
    """Nicht-negative kleinste Quadrate per projiziertem Gradientenabstieg (klein, ohne SciPy)."""
    w = np.full(X.shape[1], 1.0 / X.shape[1])
    lr = 1.0 / (np.linalg.norm(X, 2) ** 2 + 1e-9)
    for _ in range(iters):
        w = np.maximum(0.0, w - lr * (X.T @ (X @ w - y)))
    return w


def calibrate() -> dict:
    """Gewichte aus echten Aufrufen lernen, speichern und alle Clips neu bewerten."""
    samples = _samples()
    keys = list(WEIGHTS)
    status = {"samples": len(samples), "min_samples": MIN_SAMPLES, "weights": dict(WEIGHTS), "calibrated": False,
              "correlation_before": None, "correlation_after": None, "updated_at": datetime.now(UTC).isoformat()}
    if len(samples) >= 3:
        # Leistung je Plattform als Perzentil der log-Aufrufe (0..1)
        y = np.zeros(len(samples))
        for plat in {p for p, _, _ in samples}:
            idx = [i for i, (p, _, _) in enumerate(samples) if p == plat]
            v = np.log1p([samples[i][2] for i in idx])
            ranks = np.argsort(np.argsort(v)) / max(1, len(idx) - 1) if len(idx) > 1 else np.array([0.5])
            y[idx] = ranks
        X = np.array([[parts.get(k, 0.5) for k in keys] for _, parts, _ in samples])
        before = np.array([finalize(parts, WEIGHTS)["score"] for _, parts, _ in samples])
        status["correlation_before"] = _spearman(before, y)
        if len(samples) >= MIN_SAMPLES:
            w = _nnls(X - X.mean(0), y - y.mean())  # zentriert: nur Unterschiede zwischen Clips zählen
            if w.sum() > 1e-6:
                w = w / w.sum()
                n = len(samples)
                default = np.array([WEIGHTS[k] for k in keys]) / sum(WEIGHTS.values())
                blended = (n * w + PRIOR * default) / (n + PRIOR)
                status["weights"] = {k: round(float(x), 4) for k, x in zip(keys, blended, strict=True)}
                status["calibrated"] = True
            after = np.array([finalize(parts, status["weights"])["score"] for _, parts, _ in samples])
            status["correlation_after"] = _spearman(after, y)
    path = model_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(status, indent=1), encoding="utf-8")
    if status["calibrated"]:
        rescore_all(status["weights"])
    return status


def rescore_all(weights: dict[str, float]) -> None:
    with session_scope() as s:
        for c in s.exec(select(Clip)).all():
            parts = (c.virality_info or {}).get("parts")
            if parts:
                r = finalize(parts, weights, (c.virality_info or {}).get("details"))
                c.virality, c.virality_info = r["score"], {**c.virality_info, **r}
                s.add(c)
        for e in s.exec(select(Export)).all():
            parts = (e.virality_info or {}).get("parts")
            if parts:
                r = finalize(parts, weights, (e.virality_info or {}).get("details"))
                e.virality, e.virality_info = r["score"], {**e.virality_info, **r}
                s.add(e)
        s.commit()


def calibration_status() -> dict:
    p = model_path()
    base = {"samples": len(_samples()), "min_samples": MIN_SAMPLES, "weights": dict(WEIGHTS), "calibrated": False,
            "correlation_before": None, "correlation_after": None, "updated_at": None}
    if p.exists():
        try:
            base.update(json.loads(p.read_text(encoding="utf-8")))
            base["samples_now"] = len(_samples())
        except ValueError:
            pass
    base["default_weights"] = dict(WEIGHTS)
    return base


def refresh_all() -> int:
    with session_scope() as s:
        ids = [e.id for e in s.exec(select(Export)).all() if e.published]
    for eid in ids:
        refresh_export(eid)
    if ids:
        calibrate()
    return len(ids)


class StatsRefresher:
    def __init__(self) -> None:
        self._task: asyncio.Task | None = None

    async def _loop(self) -> None:
        await asyncio.sleep(60)
        while True:
            try:
                n = await asyncio.to_thread(refresh_all)
                log.info("Score-Feedback: %d Exporte aktualisiert", n)
            except Exception:
                log.exception("Score-Feedback fehlgeschlagen")
            try:
                res = await asyncio.to_thread(sync_all)
                log.info("TikTok-Auswertung: %d Videos aktualisiert", res["videos"])
            except Exception:
                log.exception("TikTok-Abruf fehlgeschlagen")
            await asyncio.sleep(max(1, get_settings().stats_interval_hours) * 3600)

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.get_running_loop().create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
            self._task = None


stats_refresher = StatsRefresher()
