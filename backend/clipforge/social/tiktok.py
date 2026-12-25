"""TikTok-Anbindung: Kennzahlen zu jedem hochgeladenen Video abrufen und ihren Verlauf speichern.

Zwei Wege zu den Zahlen (Clips als Entwurf senden: siehe drafts.py):
- „public“: öffentliches Profil über yt-dlp, nur der Nutzername ist nötig. Liefert auch gespeicherte Videos (saves).
- „api“: offizielle Anmeldung (Login Kit für Desktop, PKCE) und Display API v2. Braucht eine eigene TikTok-App
  (Client Key/Secret); im Sandbox-Modus reicht das ohne Prüfung durch TikTok für die eigenen Konten.

Wiedergabezeit, Zuschauerbindung und Traffic-Quellen gibt keiner der beiden Wege her.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from itertools import islice

from sqlmodel import select

from ..core.config import get_settings
from ..core.errors import ClipError, ErrorCode
from ..db.models import TikTokAccount, TikTokDraft, TikTokSnapshot, TikTokVideo, Watch
from ..db.session import session_scope

log = logging.getLogger("clipforge.tiktok")

AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
API = "https://open.tiktokapis.com/v2"
SCOPES = "user.info.basic,video.list"
UPLOAD_SCOPE = "video.upload"  # Clips als Entwurf ins Postfach legen; nur auf Wunsch, die App muss es freigeben
VIDEO_FIELDS = ("id,title,video_description,create_time,cover_image_url,share_url,duration,"
                "view_count,like_count,comment_count,share_count")
MAX_VIDEOS = 500  # pro Konto und Abruf
METRICS = ("views", "likes", "comments", "shares", "saves")
LOGIN_TTL = 900.0

_sync_lock = threading.Lock()
_logins: dict[str, tuple[str, float, bool]] = {}  # state -> (code_verifier, Startzeit, aus dem Dashboard)


def utc(d: datetime) -> datetime:
    """SQLite liefert Zeiten ohne Zeitzone zurück; gespeichert wird immer UTC."""
    return d.replace(tzinfo=UTC) if d.tzinfo is None else d.astimezone(UTC)


def normalize_username(value: str) -> str:
    v = value.strip()
    m = re.search(r"tiktok\.com/@([^/?#\s]+)", v)
    v = (m.group(1) if m else v.lstrip("@")).lower()
    if not re.fullmatch(r"[a-z0-9_.]{2,24}", v):
        raise ClipError(ErrorCode.INVALID_URL, "Das ist kein gültiger TikTok-Nutzername.",
                        "Nutzername wie @meinkanal oder den Link zum Profil eingeben.")
    return v


# ---------------------------------------------------------------------------------------- Öffentliches Profil
def fetch_public(username: str) -> tuple[list[dict], bool]:
    """Alle öffentlichen Videos eines Profils. Zweiter Wert: Liste ist vollständig."""
    import yt_dlp
    from yt_dlp.utils import DownloadError, ExtractorError

    from ..sources.ytdlp import base_opts, map_error

    videos: list[dict] = []
    try:
        with yt_dlp.YoutubeDL({**base_opts(), "skip_download": True}) as ydl:
            info = ydl.extract_info(f"https://www.tiktok.com/@{username}", download=False, process=False) or {}
            for e in islice(info.get("entries") or [], MAX_VIDEOS):
                if e.get("id"):
                    videos.append(_from_ytdlp(e, username))
    except (DownloadError, ExtractorError) as e:
        if videos:  # mitten in der Liste abgebrochen: vorhandene Zahlen trotzdem nutzen
            log.warning("TikTok-Profil @%s nur teilweise gelesen: %s", username, e)
            return videos, False
        if "does not have any videos" in str(e):
            return [], True
        err = map_error(e)
        if err.code == ErrorCode.DOWNLOAD_FAILED:
            err = ClipError(err.code, f"Das TikTok-Profil @{username} ließ sich nicht lesen.",
                            "Nutzernamen prüfen, das Profil muss öffentlich sein. Sonst yt-dlp aktualisieren "
                            "(uv sync --upgrade-package yt-dlp) oder die offizielle Anmeldung nutzen.", detail=str(e))
        raise err from e
    return videos, len(videos) < MAX_VIDEOS


def _from_ytdlp(e: dict, username: str) -> dict:
    thumbs = [t["url"] for t in e.get("thumbnails") or [] if t.get("url") and t.get("id") != "dynamicCover"]
    return {"id": str(e["id"]), "title": e.get("description") or e.get("title") or "",
            "url": e.get("url") or f"https://www.tiktok.com/@{username}/video/{e['id']}",
            "cover_url": thumbs[0] if thumbs else "", "duration": float(e.get("duration") or 0),
            "posted_at": _from_ts(e.get("timestamp")), "channel": e.get("channel") or "",
            "views": e.get("view_count"), "likes": e.get("like_count"), "comments": e.get("comment_count"),
            "shares": e.get("repost_count"), "saves": e.get("save_count")}


def _from_ts(ts: int | float | None) -> datetime | None:
    return datetime.fromtimestamp(ts, UTC) if ts else None


# --------------------------------------------------------------------------------------- Offizielle Schnittstelle
def _http(url: str, *, form: dict | None = None, body: dict | None = None, token: str = "") -> dict:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    data = None
    if form is not None:
        data, headers["Content-Type"] = urllib.parse.urlencode(form).encode(), "application/x-www-form-urlencoded"
    elif body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json; charset=UTF-8"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=30) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        raw = e.read()
        if not raw:
            raise ClipError(ErrorCode.NETWORK_ERROR, f"TikTok antwortet mit Fehler {e.code}.") from e
    except OSError as e:
        raise ClipError(ErrorCode.NETWORK_ERROR, "TikTok ist nicht erreichbar.", "Internetverbindung prüfen.",
                        detail=str(e)) from e
    if not raw.strip():
        return {}
    try:
        res = json.loads(raw)
    except ValueError as e:
        raise ClipError(ErrorCode.NETWORK_ERROR, "TikTok hat unlesbar geantwortet.", detail=str(raw[:300])) from e
    err = res.get("error")
    code = err.get("code") if isinstance(err, dict) else err
    if code and code != "ok":
        msg = (err.get("message") if isinstance(err, dict) else res.get("error_description")) or code
        if code == "rate_limit_exceeded":
            raise ClipError(ErrorCode.RATE_LIMITED, "TikTok bremst gerade die Abfragen.", "Später erneut abrufen.", msg)
        if code in ("access_token_invalid", "invalid_grant", "scope_not_authorized"):
            raise ClipError(ErrorCode.LOGIN_REQUIRED, "Die TikTok-Anmeldung ist abgelaufen oder wurde entzogen.",
                            "Konto erneut anmelden.", f"{code}: {msg}")
        raise ClipError(ErrorCode.DOWNLOAD_FAILED, f"TikTok lehnt die Anfrage ab: {msg}",
                        "Client Key, Client Secret und Redirect URI in der TikTok-App prüfen.", f"{code}: {msg}")
    return res


def _app_keys() -> tuple[str, str]:
    s = get_settings()
    if not s.tiktok_client_key or not s.tiktok_client_secret:
        raise ClipError(ErrorCode.CONFLICT, "Client Key und Client Secret der TikTok-App fehlen.",
                        "Beides beim Verbinden eintragen (developers.tiktok.com, eigene App).")
    return s.tiktok_client_key.strip(), s.tiktok_client_secret.strip()


def redirect_uri() -> str:
    return f"http://127.0.0.1:{get_settings().port}/api/tiktok/callback/"


def login_url(upload: bool = False, dashboard: bool = False) -> str:
    key, _ = _app_keys()
    now = time.time()
    for st in [k for k, (_, t, _d) in _logins.items() if now - t > LOGIN_TTL]:
        _logins.pop(st, None)
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    _logins[state] = (verifier, now, dashboard)
    # TikTok verlangt den SHA-256 hier als Hex, nicht wie sonst bei PKCE als Base64url
    return AUTH_URL + "?" + urllib.parse.urlencode({
        "client_key": key, "response_type": "code", "scope": f"{SCOPES},{UPLOAD_SCOPE}" if upload else SCOPES, "redirect_uri": redirect_uri(), "state": state,
        "code_challenge": hashlib.sha256(verifier.encode()).hexdigest(), "code_challenge_method": "S256"})


def _store_tokens(a: TikTokAccount, tok: dict) -> None:
    now = datetime.now(UTC)
    a.access_token = tok["access_token"]
    a.refresh_token = tok.get("refresh_token") or a.refresh_token
    a.token_expires_at = now + timedelta(seconds=int(tok.get("expires_in") or 0))


def from_dashboard(state: str) -> bool:
    """Wurde diese Anmeldung im Dashboard gestartet? Muss vor finish_login gefragt werden."""
    return _logins.get(state, ("", 0.0, False))[2]


def finish_login(code: str, state: str) -> str:
    """Anmeldung abschließen; gibt die Konto-ID zurück."""
    verifier, started, _ = _logins.pop(state, ("", 0.0, False))
    if not verifier or time.time() - started > LOGIN_TTL:
        raise ClipError(ErrorCode.CONFLICT, "Diese Anmeldung ist abgelaufen.", "Die Anmeldung neu starten.")
    key, secret = _app_keys()
    tok = _http(f"{API}/oauth/token/", form={"client_key": key, "client_secret": secret, "code": code,
                                             "grant_type": "authorization_code", "redirect_uri": redirect_uri(),
                                             "code_verifier": verifier})
    if "video.list" not in str(tok.get("scope", "")):
        raise ClipError(ErrorCode.LOGIN_REQUIRED, "Der Zugriff auf deine Videos wurde nicht erlaubt.",
                        "Bei der Anmeldung den Zugriff auf die Videoliste eingeschaltet lassen.")
    with session_scope() as s:
        a = s.exec(select(TikTokAccount).where(TikTokAccount.open_id == tok["open_id"])).first() \
            or TikTokAccount(source="api", open_id=tok["open_id"])
        _store_tokens(a, tok)
        a.scopes = str(tok.get("scope", ""))
        a.error = ""
        s.add(a)
        s.commit()
        return a.id


def _access_token(account_id: str) -> str:
    with session_scope() as s:
        a = s.get(TikTokAccount, account_id)
        if a.access_token and a.token_expires_at and utc(a.token_expires_at) > datetime.now(UTC) + timedelta(minutes=5):
            return a.access_token
        key, secret = _app_keys()
        _store_tokens(a, _http(f"{API}/oauth/token/", form={
            "client_key": key, "client_secret": secret, "grant_type": "refresh_token",
            "refresh_token": a.refresh_token}))
        s.add(a)
        s.commit()
        return a.access_token


def fetch_api(account_id: str) -> tuple[list[dict], bool, dict]:
    token = _access_token(account_id)
    user = _http(f"{API}/user/info/?fields=open_id,display_name,avatar_url", token=token).get("data", {}).get("user", {})
    videos: list[dict] = []
    cursor, more = None, True
    while more and len(videos) < MAX_VIDEOS:
        body = {"max_count": 20, **({"cursor": cursor} if cursor else {})}
        data = _http(f"{API}/video/list/?fields={VIDEO_FIELDS}", body=body, token=token).get("data", {})
        for v in data.get("videos") or []:
            videos.append({
                "id": str(v["id"]), "title": v.get("video_description") or v.get("title") or "",
                "url": (v.get("share_url") or "").split("?")[0], "cover_url": v.get("cover_image_url") or "",
                "duration": float(v.get("duration") or 0), "posted_at": _from_ts(v.get("create_time")),
                "views": v.get("view_count"), "likes": v.get("like_count"), "comments": v.get("comment_count"),
                "shares": v.get("share_count"), "saves": None})
        more = bool(data.get("has_more")) and data.get("cursor") != cursor
        cursor = data.get("cursor")
    return videos, not more, user


# ---------------------------------------------------------------------------------------------------- Abgleich
def _store(s, account: TikTokAccount, videos: list[dict], complete: bool, now: datetime) -> None:
    seen = set()
    for v in videos:
        seen.add(v["id"])
        row = s.get(TikTokVideo, v["id"]) or TikTokVideo(id=v["id"], account_id=account.id, first_seen_at=now)
        row.account_id, row.listed, row.updated_at = account.id, True, now
        for k in ("title", "url", "cover_url", "duration", "posted_at"):
            if v.get(k):
                setattr(row, k, v[k])
        for k in METRICS:
            setattr(row, k, v.get(k))
        s.add(row)
        last = s.exec(select(TikTokSnapshot).where(TikTokSnapshot.video_id == row.id)
                      .order_by(TikTokSnapshot.at.desc())).first()
        # Zwischenstand nur bei Änderung oder am neuen Tag, damit die Datenbank klein bleibt
        if row.views is not None and (last is None or any(getattr(last, k) != getattr(row, k) for k in METRICS)
                                      or utc(last.at).astimezone().date() != now.astimezone().date()):
            s.add(TikTokSnapshot(video_id=row.id, at=now, **{k: getattr(row, k) for k in METRICS}))
    if complete:
        for row in s.exec(select(TikTokVideo).where(TikTokVideo.account_id == account.id)).all():
            if row.id not in seen and row.listed:
                row.listed = False  # gelöscht oder privat gestellt; Verlauf bleibt erhalten
                s.add(row)


def _merge_same_channel(s, account: TikTokAccount) -> None:
    """Wird ein Konto offiziell angemeldet, das schon öffentlich verfolgt wird, übernimmt es dessen Verlauf."""
    if not account.username:
        return
    for other in s.exec(select(TikTokAccount).where(TikTokAccount.username == account.username,
                                                    TikTokAccount.id != account.id)).all():
        for v in s.exec(select(TikTokVideo).where(TikTokVideo.account_id == other.id)).all():
            v.account_id = account.id
            s.add(v)
        s.delete(other)


def sync_account(account_id: str) -> int:
    with _sync_lock:
        with session_scope() as s:
            a = s.get(TikTokAccount, account_id)
            if not a:
                raise ClipError(ErrorCode.NOT_FOUND, "TikTok-Konto nicht gefunden.")
            source, username = a.source, a.username
        try:
            user: dict = {}
            if source == "api":
                videos, complete, user = fetch_api(account_id)
            else:
                videos, complete = fetch_public(username)
        except ClipError as e:
            with session_scope() as s:
                a = s.get(TikTokAccount, account_id)
                a.error = f"{e.message} {e.hint}".strip()
                s.add(a)
                s.commit()
            raise
        now = datetime.now(UTC)
        with session_scope() as s:
            a = s.get(TikTokAccount, account_id)
            a.error, a.synced_at = "", now
            a.display_name = user.get("display_name") or next((v["channel"] for v in videos if v.get("channel")), "") \
                or a.display_name
            a.avatar_url = user.get("avatar_url") or a.avatar_url
            if source == "api":
                m = next((m for v in videos if (m := re.search(r"/@([^/]+)/", v["url"]))), None)
                a.username = m.group(1).lower() if m else a.username
                _merge_same_channel(s, a)
            s.add(a)
            _store(s, a, videos, complete, now)
            s.commit()
        return len(videos)


def add_public(username: str) -> str:
    name = normalize_username(username)
    with session_scope() as s:
        if s.exec(select(TikTokAccount).where(TikTokAccount.username == name)).first():
            raise ClipError(ErrorCode.CONFLICT, f"@{name} ist schon verbunden.")
        a = TikTokAccount(source="public", username=name)
        s.add(a)
        s.commit()
        aid = a.id
    try:
        sync_account(aid)
    except Exception:
        remove(aid)  # Tippfehler und private Profile gar nicht erst speichern
        raise
    return aid


def remove(account_id: str) -> None:
    with session_scope() as s:
        a = s.get(TikTokAccount, account_id)
        if not a:
            raise ClipError(ErrorCode.NOT_FOUND, "TikTok-Konto nicht gefunden.")
        if a.access_token:
            try:
                key, secret = _app_keys()
                _http(f"{API}/oauth/revoke/", form={"client_key": key, "client_secret": secret,
                                                    "token": a.access_token})
            except ClipError as e:
                log.info("TikTok-Zugriff nicht widerrufen: %s", e.message)
        for v in s.exec(select(TikTokVideo).where(TikTokVideo.account_id == account_id)).all():
            for snap in s.exec(select(TikTokSnapshot).where(TikTokSnapshot.video_id == v.id)).all():
                s.delete(snap)
            s.delete(v)
        for w in s.exec(select(Watch).where(Watch.tiktok_account_id == account_id)).all():
            w.tiktok_account_id = ""
            s.add(w)
        for d in s.exec(select(TikTokDraft).where(TikTokDraft.account_id == account_id,
                                                  TikTokDraft.status == "waiting")).all():
            d.status = "discarded"
            s.add(d)
        s.delete(a)
        s.commit()


def sync_all() -> dict:
    """Alle Konten abrufen; ein fehlerhaftes Konto hält die anderen nicht auf (Fehler steht am Konto)."""
    with session_scope() as s:
        ids = [a.id for a in s.exec(select(TikTokAccount)).all()]
    n, failed = 0, 0
    for aid in ids:
        try:
            n += sync_account(aid)
        except ClipError as e:
            failed += 1
            log.warning("TikTok-Abruf fehlgeschlagen: %s", e.message)
    return {"accounts": len(ids), "videos": n, "failed": failed}
