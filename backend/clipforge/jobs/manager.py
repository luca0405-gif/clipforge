"""Job-Queue im Prozess: SQLite als Speicher, asyncio für Planung, Threads für die eigentliche Arbeit.

Fortschritt wird gedrosselt in die DB geschrieben und sofort an alle WebSocket-Clients verteilt.
"""
from __future__ import annotations

import asyncio
import logging
import subprocess
import threading
import time
import traceback
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlmodel import select

from ..core.errors import ClipError, ErrorCode
from ..db.models import Job
from ..db.session import session_scope

log = logging.getLogger("clipforge.jobs")

Handler = Callable[["JobContext"], dict[str, Any] | None]


class Cancelled(Exception):
    pass


# Nach einem Absturz/Neustart werden laufende Jobs so oft automatisch fortgesetzt, danach manuell per „Fortsetzen“
MAX_AUTO_RESUME = 2
# Vorübergehende Fehler (Netz, Rate-Limit) werden mit Wartezeit automatisch erneut versucht
TRANSIENT = {ErrorCode.NETWORK_ERROR, ErrorCode.RATE_LIMITED, ErrorCode.DOWNLOAD_FAILED}
MAX_RETRIES = 2
RETRY_DELAYS = (15, 60)


class JobContext:
    def __init__(self, manager: JobManager, job: Job) -> None:
        self.manager = manager
        self.job_id = job.id
        self.kind = job.kind
        self.project_id = job.project_id
        self.ref_id = job.ref_id
        self.payload = dict(job.payload or {})
        # > 0, wenn der Job fortgesetzt wird: Handler überspringen bereits erledigte Schritte (Checkpoints)
        self.attempt = int(self.payload.get("_attempt", 0))
        self.cancel_event = threading.Event()
        self._procs: list[subprocess.Popen] = []
        self._last_db = 0.0
        self._progress = 0.0
        self._stage = ""

    # -- Fortschritt -------------------------------------------------------
    def progress(self, value: float | None = None, stage: str | None = None) -> None:
        self.check_cancel()
        if value is not None:
            self._progress = max(0.0, min(1.0, value))
        if stage is not None:
            self._stage = stage
        now = time.monotonic()
        persist = stage is not None or now - self._last_db > 1.0
        if persist:
            self._last_db = now
            self.manager._update(self.job_id, progress=self._progress, stage=self._stage)
        self.manager._emit({"type": "job.progress", "id": self.job_id, "kind": self.kind,
                            "project_id": self.project_id, "ref_id": self.ref_id,
                            "progress": self._progress, "stage": self._stage})

    def sub(self, start: float, end: float, stage: str | None = None) -> Callable[[float], None]:
        """Progress-Callback für einen Teilabschnitt [start, end] des Gesamtfortschritts."""
        if stage:
            self.progress(start, stage)

        def cb(frac: float) -> None:
            self.progress(start + (end - start) * max(0.0, min(1.0, frac)))

        return cb

    # -- Abbruch -----------------------------------------------------------
    def check_cancel(self) -> None:
        if self.cancel_event.is_set():
            raise Cancelled()

    def track(self, proc: subprocess.Popen) -> subprocess.Popen:
        self._procs.append(proc)
        return proc

    def kill_processes(self) -> None:
        for p in self._procs:
            if p.poll() is None:
                try:
                    p.kill()
                except OSError:
                    pass

    def submit(self, kind: str, payload: dict | None = None, ref_id: str = "") -> str:
        """Folgejob aus dem Worker-Thread heraus einreihen."""
        return self.manager.submit_threadsafe(kind, self.project_id, payload or {}, ref_id)


class JobManager:
    def __init__(self) -> None:
        self.handlers: dict[str, Handler] = {}
        self.limits: dict[str, int] = {}
        self._sems: dict[str, asyncio.Semaphore] = {}
        self._running: dict[str, JobContext] = {}
        self._subscribers: set[asyncio.Queue] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._tasks: set[asyncio.Task] = set()
        self.on_finish: list[Callable[[Job], None]] = []

    def register(self, kind: str, handler: Handler, limit: int = 1) -> None:
        self.handlers[kind] = handler
        self.limits[kind] = limit

    # -- Lebenszyklus ------------------------------------------------------
    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._sems = {k: asyncio.Semaphore(v) for k, v in self.limits.items()}
        requeue: list[str] = []
        with session_scope() as s:
            for job in s.exec(select(Job).where(Job.status.in_(["queued", "running"]))).all():  # type: ignore[attr-defined]
                if job.status == "running":
                    attempt = int((job.payload or {}).get("_attempt", 0))
                    if attempt < MAX_AUTO_RESUME:
                        # Unterbrochen (Absturz, Neustart, Stromausfall): ab dem letzten Checkpoint fortsetzen
                        job.status = "queued"
                        job.stage = "Wird nach Neustart fortgesetzt"
                        job.payload = {**(job.payload or {}), "_attempt": attempt + 1}
                        requeue.append(job.id)
                    else:
                        job.status = "error"
                        job.error = ClipError(ErrorCode.CANCELLED, "Job wurde mehrfach unterbrochen.",
                                              "Mit „Fortsetzen“ ab dem letzten Zwischenstand neu starten.").to_dict()
                        job.stage = "Fehler"
                        self._notify_finish(job)
                    job.updated_at = datetime.now(UTC)
                    s.add(job)
                else:
                    requeue.append(job.id)
            s.commit()
        for jid in requeue:
            self._schedule(jid)

    async def stop(self) -> None:
        for ctx in list(self._running.values()):
            ctx.cancel_event.set()
            ctx.kill_processes()
        for t in list(self._tasks):
            t.cancel()

    # -- Events ------------------------------------------------------------
    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=500)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)

    def _emit(self, event: dict) -> None:
        if not self._loop:
            return

        def push() -> None:
            for q in list(self._subscribers):
                if q.full():
                    try:
                        q.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                q.put_nowait(event)

        try:
            if threading.current_thread() is threading.main_thread() and self._loop.is_running():
                try:
                    asyncio.get_running_loop()
                    push()
                    return
                except RuntimeError:
                    pass
            self._loop.call_soon_threadsafe(push)
        except RuntimeError:
            pass  # Loop beendet

    def emit(self, event: dict) -> None:
        self._emit(event)

    # -- Einreihen ---------------------------------------------------------
    def submit(self, kind: str, project_id: str = "", payload: dict | None = None, ref_id: str = "") -> Job:
        if kind not in self.handlers:
            raise ClipError(ErrorCode.INTERNAL, f"Unbekannter Job-Typ {kind}")
        job = Job(kind=kind, project_id=project_id, payload=payload or {}, ref_id=ref_id, stage="Wartet")
        with session_scope() as s:
            s.add(job)
            s.commit()
            s.refresh(job)
        self._emit({"type": "job.created", "job": job.model_dump(mode="json")})
        if self._loop:
            self._loop.call_soon_threadsafe(self._schedule, job.id)
        return job

    def submit_threadsafe(self, kind: str, project_id: str, payload: dict, ref_id: str = "") -> str:
        return self.submit(kind, project_id, payload, ref_id).id

    def cancel(self, job_id: str) -> bool:
        ctx = self._running.get(job_id)
        if ctx:
            ctx.cancel_event.set()
            ctx.kill_processes()
            return True
        with session_scope() as s:
            job = s.get(Job, job_id)
            if job and job.status == "queued":
                job.status = "cancelled"
                job.stage = "Abgebrochen"
                s.add(job)
                s.commit()
                self._emit({"type": "job.finished", "job": job.model_dump(mode="json")})
                self._notify_finish(job)
                return True
        return False

    def resume(self, job_id: str) -> Job:
        """Fehlgeschlagenen oder abgebrochenen Job ab dem letzten Checkpoint fortsetzen (gleiche Job-ID)."""
        with session_scope() as s:
            job = s.get(Job, job_id)
            if not job:
                raise ClipError(ErrorCode.NOT_FOUND, "Job nicht gefunden.")
            if job.status not in ("error", "cancelled"):
                raise ClipError(ErrorCode.CONFLICT, "Nur fehlgeschlagene oder abgebrochene Jobs lassen sich fortsetzen.")
            job.status = "queued"
            job.error = None
            job.stage = "Wird fortgesetzt"
            job.payload = {**(job.payload or {}), "_attempt": int((job.payload or {}).get("_attempt", 0)) + 1}
            job.updated_at = datetime.now(UTC)
            s.add(job)
            s.commit()
            s.refresh(job)
        self._emit({"type": "job.created", "job": job.model_dump(mode="json")})
        if self._loop:
            self._loop.call_soon_threadsafe(self._schedule, job.id)
        return job

    def _retry_later(self, job_id: str, delay: float) -> None:
        if self._loop:  # läuft im Event-Loop (aus _run)
            self._loop.call_later(delay, self._schedule, job_id)

    def _schedule(self, job_id: str) -> None:
        task = asyncio.ensure_future(self._run(job_id))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _run(self, job_id: str) -> None:
        with session_scope() as s:
            job = s.get(Job, job_id)
            if not job or job.status != "queued":
                return
            kind = job.kind
        async with self._sems.setdefault(kind, asyncio.Semaphore(self.limits.get(kind, 1))):
            with session_scope() as s:
                job = s.get(Job, job_id)
                if not job or job.status != "queued":
                    return
                job.status = "running"
                job.stage = "Startet"
                job.updated_at = datetime.now(UTC)
                s.add(job)
                s.commit()
                ctx = JobContext(self, job)
            self._running[job_id] = ctx
            self._emit({"type": "job.started", "job": job.model_dump(mode="json")})
            status, result, error = "done", {}, None
            try:
                result = await asyncio.to_thread(self.handlers[kind], ctx) or {}
            except Cancelled:
                status, error = "cancelled", ClipError(ErrorCode.CANCELLED, "Abgebrochen.").to_dict()
            except ClipError as e:
                status, error = "error", e.to_dict()
                log.warning("Job %s (%s) fehlgeschlagen: %s %s", job_id, kind, e.code, e.message)
                retries = int(ctx.payload.get("_retries", 0))
                if e.code in TRANSIENT and retries < MAX_RETRIES and not ctx.cancel_event.is_set():
                    status = "retry"
            except Exception as e:
                if ctx.cancel_event.is_set():
                    status, error = "cancelled", ClipError(ErrorCode.CANCELLED, "Abgebrochen.").to_dict()
                else:
                    status = "error"
                    error = ClipError(ErrorCode.INTERNAL, f"Unerwarteter Fehler: {e}",
                                      detail=traceback.format_exc()).to_dict()
                    log.exception("Job %s (%s) abgestürzt", job_id, kind)
            finally:
                self._running.pop(job_id, None)
            if status == "retry":
                delay = RETRY_DELAYS[min(int(ctx.payload.get("_retries", 0)), len(RETRY_DELAYS) - 1)]
                with session_scope() as s:
                    job = s.get(Job, job_id)
                    assert job
                    job.status = "queued"
                    job.stage = f"Netzwerkfehler – neuer Versuch in {delay} s"
                    job.payload = {**(job.payload or {}), "_retries": int(ctx.payload.get("_retries", 0)) + 1,
                                   "_attempt": ctx.attempt + 1}
                    job.updated_at = datetime.now(UTC)
                    s.add(job)
                    s.commit()
                    s.refresh(job)
                self._emit({"type": "job.progress", "id": job_id, "kind": kind, "project_id": job.project_id,
                            "ref_id": job.ref_id, "progress": job.progress, "stage": job.stage})
                self._retry_later(job_id, delay)
                return
            with session_scope() as s:
                job = s.get(Job, job_id)
                assert job
                job.status = status
                job.result = result
                job.error = error
                if status == "done":
                    job.progress = 1.0
                    job.stage = "Fertig"
                elif status == "cancelled":
                    job.stage = "Abgebrochen"
                else:
                    job.stage = "Fehler"
                job.updated_at = datetime.now(UTC)
                s.add(job)
                s.commit()
                s.refresh(job)
            self._emit({"type": "job.finished", "job": job.model_dump(mode="json")})
            self._notify_finish(job)

    def _notify_finish(self, job: Job) -> None:
        for cb in self.on_finish:
            try:
                cb(job)
            except Exception:
                log.exception("on_finish-Callback fehlgeschlagen")

    def _update(self, job_id: str, **fields: Any) -> None:
        with session_scope() as s:
            job = s.get(Job, job_id)
            if not job:
                return
            for k, v in fields.items():
                setattr(job, k, v)
            job.updated_at = datetime.now(UTC)
            s.add(job)
            s.commit()


manager = JobManager()
