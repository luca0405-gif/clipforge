"""Fertige Clips als Entwurf ins TikTok-Postfach legen (Content Posting API, Berechtigung video.upload).

Veröffentlicht wird hier nichts: Der Kontoinhaber öffnet die Benachrichtigung in der TikTok-App, prüft den Clip und
postet ihn selbst. TikTok nimmt höchstens 5 noch nicht gepostete Entwürfe in 24 Stunden an und übernimmt auf diesem
Weg keinen Beschreibungstext, der kommt auf Wunsch als Benachrichtigung aufs Handy (phone.py). Weitere Clips warten; der neueste ist immer zuerst dran.
"""
from __future__ import annotations

import logging
import threading
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlmodel import Session, col, select

from ..core.errors import ClipError, ErrorCode
from ..db.models import Clip, Export, Project, TikTokAccount, TikTokDraft, Watch
from ..db.session import session_scope
from . import phone, tiktok

log = logging.getLogger("clipforge.drafts")

MAX_OPEN = 5
WINDOW = timedelta(hours=24)
STALE = timedelta(hours=48)  # so lange wartet ein Clip höchstens, bzw. so lange wird auf das Posten gewartet
MAX_ATTEMPTS = 5
CHUNK = 32 * 1024 * 1024  # TikTok: 5–64 MB je Teil, der letzte darf bis 128 MB haben
SINGLE_MAX = 64 * 1024 * 1024
OPEN = ("processing", "inbox")
_lock = threading.Lock()


def can_upload(a: TikTokAccount | None) -> bool:
    return bool(a and a.source == "api" and tiktok.UPLOAD_SCOPE in a.scopes.split(","))


def require_account(s: Session, account_id: str) -> None:
    if not can_upload(s.get(TikTokAccount, account_id)):
        raise ClipError(ErrorCode.CONFLICT, "Dieses TikTok-Konto darf noch keine Entwürfe empfangen.",
                        "Unter TikTok > Konten offiziell anmelden und dabei „Clips als Entwurf senden“ einschalten.")


def enqueue(export_id: str) -> None:
    """Nach dem Rendern: Clips aus „Neueste Clips“ einreihen, wenn für den Kanal ein TikTok-Konto gewählt ist."""
    with session_scope() as s:
        e = s.get(Export, export_id)
        p = s.get(Project, e.project_id) if e else None
        w = s.get(Watch, p.meta.get("watch_id", "")) if p else None
        if not w or w.mode != "clips" or not w.tiktok_account_id:
            return
        if s.exec(select(TikTokDraft).where(TikTokDraft.export_id == export_id)).first():
            return
        # Neu exportiert, z. B. mit korrigiertem Untertitel: ersetzt die noch nicht gesendete Fassung
        for old in s.exec(select(TikTokDraft).where(TikTokDraft.project_id == p.id,
                                                    col(TikTokDraft.status).in_(("waiting", "error")))).all():
            old.status = "discarded"
            s.add(old)
        created = p.meta.get("clip_created_at")
        s.add(TikTokDraft(export_id=e.id, project_id=p.id, account_id=w.tiktok_account_id, title=e.title,
                          channel=w.channel, clip_created_at=datetime.fromisoformat(created) if created else e.created_at))
        s.commit()


def add(export_id: str, account_id: str) -> str:
    """„Hochladen“ in der Bibliothek: ein fertiges Video für das gewählte Konto einreihen; gibt die Entwurfs-ID zurück."""
    with session_scope() as s:
        e = s.get(Export, export_id)
        if not e:
            raise ClipError(ErrorCode.NOT_FOUND, "Export nicht gefunden.")
        if e.status != "done" or not e.path or not Path(e.path).is_file():
            raise ClipError(ErrorCode.CONFLICT, "Das Video ist nicht fertig oder die Datei fehlt.", "Den Clip erneut exportieren.")
        require_account(s, account_id)
        rows = s.exec(select(TikTokDraft).where(TikTokDraft.export_id == export_id, TikTokDraft.account_id == account_id)).all()
        if any(d.status in OPEN for d in rows):
            raise ClipError(ErrorCode.CONFLICT, "Das Video liegt schon bei diesem TikTok-Konto.",
                            "In der TikTok-App die Benachrichtigung im Postfach öffnen und dort posten.")
        p = s.get(Project, e.project_id)
        meta = p.meta if p else {}
        w = s.get(Watch, meta.get("watch_id", ""))
        created = meta.get("clip_created_at")
        # Bereits Gepostetes bleibt als eigener Eintrag stehen, alles andere wird wiederverwendet
        d = next((d for d in rows if d.status != "posted"), None) or TikTokDraft(
            export_id=e.id, project_id=e.project_id, account_id=account_id, channel=w.channel if w else "",
            clip_created_at=datetime.fromisoformat(created) if created else e.created_at)
        d.title, d.status, d.error, d.attempts, d.created_at = e.title, "waiting", "", 0, datetime.now(UTC)
        s.add(d)
        s.commit()
        return d.id


# ------------------------------------------------------------------------------------------------- Übertragung
def chunk_plan(size: int) -> tuple[int, int]:
    """(chunk_size, total_chunk_count); der letzte Teil nimmt den Rest auf."""
    return (size, 1) if size <= SINGLE_MAX else (CHUNK, size // CHUNK)


def _put(url: str, data: bytes, start: int, size: int) -> None:
    req = urllib.request.Request(url, data=data, method="PUT", headers={
        "Content-Type": "video/mp4", "Content-Range": f"bytes {start}-{start + len(data) - 1}/{size}"})
    try:
        with urllib.request.urlopen(req, timeout=300):
            pass
    except OSError as e:  # auch HTTPError: die Übertragung beginnt beim nächsten Versuch neu
        raise ClipError(ErrorCode.NETWORK_ERROR, "Der Clip ließ sich nicht zu TikTok übertragen.",
                        "ClipForge versucht es erneut.", detail=str(e)) from e


def send(account_id: str, path: Path) -> str:
    """Datei als Entwurf übertragen; gibt die publish_id zurück."""
    size = path.stat().st_size
    chunk, count = chunk_plan(size)
    data = tiktok._http(f"{tiktok.API}/post/publish/inbox/video/init/", token=tiktok._access_token(account_id), body={
        "source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk,
                        "total_chunk_count": count}})["data"]
    with path.open("rb") as f:
        for i in range(count):
            start = i * chunk
            _put(data["upload_url"], f.read(chunk if i < count - 1 else size - start), start, size)
    return data["publish_id"]


def _save(draft_id: str, **fields) -> None:
    with session_scope() as s:
        d = s.get(TikTokDraft, draft_id)
        if d:
            for k, v in fields.items():
                setattr(d, k, v)
            s.add(d)
            s.commit()


# --------------------------------------------------------------------------------------------------- Warteschlange
def _refresh(d: TikTokDraft, now: datetime) -> None:
    """Stand eines gesendeten Entwurfs abfragen; nach dem Posten den Link für die Auswertung eintragen."""
    if d.sent_at and now - tiktok.utc(d.sent_at) > STALE:
        _save(d.id, status="expired")
        return
    data = tiktok._http(f"{tiktok.API}/post/publish/status/fetch/", token=tiktok._access_token(d.account_id),
                        body={"publish_id": d.publish_id}).get("data", {})
    st = data.get("status")
    if st == "FAILED":
        _save(d.id, status="error", error=f"TikTok hat den Clip abgelehnt ({data.get('fail_reason') or 'ohne Grund'}).")
    elif st == "SEND_TO_USER_INBOX":
        _save(d.id, status="inbox")
        if d.status == "processing" and phone.enabled():
            try:
                to_phone(d.id)
            except ClipError as e:  # Der Entwurf liegt trotzdem bei TikTok
                log.warning("Text für Entwurf %s: %s %s", d.id, e.message, e.detail)
                _save(d.id, error=f"{e.message} {e.hint}")
    elif st == "PUBLISH_COMPLETE":
        _save(d.id, status="posted")
        # Der Feldname ist in TikToks Schnittstelle so geschrieben
        ids = data.get("publicaly_available_post_id") or []
        with session_scope() as s:
            a, e = s.get(TikTokAccount, d.account_id), s.get(Export, d.export_id)
            if ids and e and a and a.username:
                url = f"https://www.tiktok.com/@{a.username}/video/{ids[0]}"
                if all(p.get("url") != url for p in e.published):
                    e.published = [*e.published, {"platform": "tiktok", "url": url, "views": None}]
                    s.add(e)
                    s.commit()


def _send_waiting(account_id: str, now: datetime, first: str = "") -> None:
    with session_scope() as s:
        rows = s.exec(select(TikTokDraft).where(TikTokDraft.account_id == account_id)
                      .order_by(col(TikTokDraft.clip_created_at).desc())).all()
        allowed = can_upload(s.get(TikTokAccount, account_id))
        paths = {d.id: (e.path if (e := s.get(Export, d.export_id)) else "") for d in rows if d.status == "waiting"}
    free = MAX_OPEN - sum(1 for d in rows if d.status in OPEN and d.sent_at and now - tiktok.utc(d.sent_at) < WINDOW)
    for d in sorted(rows, key=lambda d: d.id != first):  # sonst bleibt es bei „neueste zuerst“
        if d.status != "waiting":
            continue
        if now - tiktok.utc(d.created_at) > STALE:
            _save(d.id, status="expired")
            continue
        if not allowed:
            _save(d.id, error="Das TikTok-Konto darf keine Entwürfe mehr empfangen. Bitte neu anmelden.")
            continue
        if free <= 0:
            continue
        path = Path(paths[d.id])
        if not paths[d.id] or not path.is_file():
            _save(d.id, status="error", error="Die Videodatei ist nicht mehr vorhanden.")
            continue
        try:
            publish_id = send(account_id, path)
        except ClipError as e:
            if e.detail.startswith("spam_risk_too_many_pending_share"):
                _save(d.id, error="TikTok nimmt erst wieder Entwürfe an, wenn du offene postest oder verwirfst.")
                return
            retry = e.code in (ErrorCode.NETWORK_ERROR, ErrorCode.RATE_LIMITED) and d.attempts + 1 < MAX_ATTEMPTS
            _save(d.id, status="waiting" if retry else "error", attempts=d.attempts + 1,
                  error=f"{e.message} {e.hint}".strip())
            log.warning("TikTok-Entwurf %s: %s %s", d.id, e.message, e.detail)
            return  # Netz, Anmeldung oder Drosselung betreffen meist auch die nächsten
        _save(d.id, status="processing", publish_id=publish_id, sent_at=now, error="")
        free -= 1


def tick(first: str = "") -> None:
    """Ein Durchgang: Stand gesendeter Entwürfe abfragen, danach wartende senden, den Entwurf `first` zuerst."""
    with _lock:
        now = datetime.now(UTC)
        with session_scope() as s:
            rows = s.exec(select(TikTokDraft).where(col(TikTokDraft.status).in_((*OPEN, "waiting")))).all()
        for d in rows:
            if d.status in OPEN:
                try:
                    _refresh(d, now)
                except ClipError as e:
                    log.info("Stand von Entwurf %s nicht abrufbar: %s", d.id, e.message)
        for account_id in {d.account_id for d in rows if d.status == "waiting"}:
            _send_waiting(account_id, now, first)


def _text(s: Session, d: TikTokDraft) -> str:
    """Fertiger Beschreibungstext, immer mit dem aktuellen Stand von Clip und Kanal."""
    e = s.get(Export, d.export_id)
    c = s.get(Clip, e.clip_id) if e else None
    w = s.exec(select(Watch).where(Watch.channel == d.channel)).first() if d.channel else None
    handle = w.tiktok_handle if w else phone.HANDLES.get(d.channel, "")
    return phone.post_text(d.title, (c.post if c else None) or {}, d.channel, handle)


def to_phone(draft_id: str) -> None:
    with session_scope() as s:
        d = s.get(TikTokDraft, draft_id)
        if not d:
            raise ClipError(ErrorCode.NOT_FOUND, "Entwurf nicht gefunden.")
        text, at_tiktok = _text(s, d), d.status == "inbox"
    phone.send_text("Clip liegt im TikTok-Postfach" if at_tiktok else "Text für TikTok", text)
    if at_tiktok:
        _save(draft_id, error="")


def listing(s: Session, limit: int = 30) -> list[dict]:
    """Neueste zuerst, mit fertigem Beschreibungstext zum Einfügen in TikTok."""
    rows = s.exec(select(TikTokDraft).order_by(col(TikTokDraft.created_at).desc()).limit(limit)).all()
    accounts = {a.id: a.username or a.display_name for a in s.exec(select(TikTokAccount)).all()}
    out = []
    for d in rows:
        e = s.get(Export, d.export_id)
        out.append({**d.model_dump(mode="json", exclude={"publish_id"}), "text": _text(s, d),
                    "account": accounts.get(d.account_id, ""), "has_file": bool(e and e.path)})
    return out


def retry(draft_id: str) -> None:
    with session_scope() as s:
        d = s.get(TikTokDraft, draft_id)
        if not d:
            raise ClipError(ErrorCode.NOT_FOUND, "Entwurf nicht gefunden.")
        if d.status not in ("error", "expired"):
            raise ClipError(ErrorCode.CONFLICT, "Nur fehlgeschlagene oder abgelaufene Entwürfe lassen sich erneut senden.")
        d.status, d.error, d.attempts, d.created_at = "waiting", "", 0, datetime.now(UTC)
        s.add(d)
        s.commit()


def discard(draft_id: str) -> None:
    """Aus der Warteschlange nehmen. Der Eintrag bleibt, damit der Clip nicht erneut eingereiht wird."""
    with session_scope() as s:
        d = s.get(TikTokDraft, draft_id)
        if not d:
            raise ClipError(ErrorCode.NOT_FOUND, "Entwurf nicht gefunden.")
        if d.status in (*OPEN, "posted"):
            raise ClipError(ErrorCode.CONFLICT, "Der Clip ist schon bei TikTok.", "Dort verwerfen oder löschen.")
        d.status = "discarded"
        s.add(d)
        s.commit()
