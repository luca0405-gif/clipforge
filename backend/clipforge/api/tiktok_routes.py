"""TikTok-Auswertung. Die lesenden Endpunkte darf auch das LifeOS-Dashboard direkt aus dem Browser abrufen."""
from __future__ import annotations

import asyncio
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlmodel import Session

from ..core.config import get_settings
from ..core.errors import ClipError, ErrorCode
from ..db.session import get_session
from ..social import analytics, drafts, phone, tiktok
from .dashboard import allow_dashboard

router = APIRouter(prefix="/api/tiktok", tags=["tiktok"])
shared = [Depends(allow_dashboard)]


class AccountAdd(BaseModel):
    username: str = Field(min_length=2, max_length=200)


@router.get("/overview", dependencies=shared)
def get_overview(account: str | None = None, days: int = Query(28, ge=1, le=365),
                 s: Session = Depends(get_session)) -> dict:
    """Konten, Summen, neue Aufrufe pro Tag und alle Videos mit ihren Kennzahlen."""
    return analytics.overview(s, account, days)


@router.get("/videos/{video_id}", dependencies=shared)
def get_video(video_id: str, s: Session = Depends(get_session)) -> dict:
    """Kennzahlen eines Videos mit gespeichertem Verlauf."""
    return analytics.video_detail(s, video_id)


@router.post("/sync", dependencies=shared)
async def sync() -> dict:
    return await asyncio.to_thread(tiktok.sync_all)


@router.post("/accounts", status_code=201)
async def add_account(body: AccountAdd) -> dict:
    return {"id": await asyncio.to_thread(tiktok.add_public, body.username)}


@router.delete("/accounts/{account_id}", status_code=204)
def delete_account(account_id: str) -> None:
    tiktok.remove(account_id)


@router.get("/login")
def login_info() -> dict:
    s = get_settings()
    return {"redirect_uri": tiktok.redirect_uri(), "scopes": tiktok.SCOPES.split(","),
            "upload_scope": tiktok.UPLOAD_SCOPE,
            "configured": bool(s.tiktok_client_key and s.tiktok_client_secret)}


class LoginStart(BaseModel):
    upload: bool = False  # zusätzlich erlauben, Clips als Entwurf zu senden (Berechtigung video.upload)
    dashboard: bool = False  # im LifeOS-Dashboard gestartet: danach dorthin zurückschicken statt in die ClipForge-Oberfläche


@router.post("/login")
def start_login(body: LoginStart | None = None) -> dict:
    body = body or LoginStart()
    return {"url": tiktok.login_url(body.upload, body.dashboard)}


@router.get("/drafts")
def list_drafts(limit: int = Query(30, ge=1, le=1000), s: Session = Depends(get_session)) -> list[dict]:
    """Clips auf dem Weg ins TikTok-Postfach, neueste zuerst."""
    return drafts.listing(s, limit)


class NewDraft(BaseModel):
    export_id: str
    account_id: str


@router.post("/drafts", status_code=204)
async def add_draft(body: NewDraft) -> None:
    """Ein fertiges Video sofort als Entwurf ins TikTok-Postfach senden. Gepostet wird erst in der TikTok-App."""
    draft_id = drafts.add(body.export_id, body.account_id)
    await asyncio.to_thread(drafts.tick, draft_id)


@router.post("/drafts/{draft_id}/retry", status_code=204)
async def retry_draft(draft_id: str) -> None:
    drafts.retry(draft_id)
    await asyncio.to_thread(drafts.tick)


@router.post("/drafts/{draft_id}/phone", status_code=204)
def draft_to_phone(draft_id: str) -> None:
    drafts.to_phone(draft_id)


class PhoneSwitch(BaseModel):
    enabled: bool


@router.get("/phone")
def get_phone() -> dict:
    """Handy-Benachrichtigung mit dem Beschreibungstext: Zustand und QR-Code zum Abonnieren."""
    return phone.info()


@router.put("/phone")
def put_phone(body: PhoneSwitch) -> dict:
    return phone.switch(body.enabled)


@router.post("/phone/test", status_code=204)
def test_phone() -> None:
    phone.send_text("ClipForge ist verbunden", "Tippe auf „Text kopieren“ und füge ihn in TikTok ein. #test")


@router.delete("/drafts/{draft_id}", status_code=204)
def discard_draft(draft_id: str) -> None:
    drafts.discard(draft_id)


@router.get("/callback/", include_in_schema=False)
async def callback(code: str = "", state: str = "", error: str = "", error_description: str = "") -> RedirectResponse:
    """Rücksprung von TikTok; das Ergebnis zeigt die Auswertungsseite an (oder die Verbindungsseite des Dashboards)."""
    page = "/tiktok/verbinden" if tiktok.from_dashboard(state) else "/tiktok"
    try:
        if error or not code:
            raise ClipError(ErrorCode.LOGIN_REQUIRED, "TikTok hat die Anmeldung abgebrochen.",
                            error_description or error)
        account_id = await asyncio.to_thread(tiktok.finish_login, code, state)
        await asyncio.to_thread(tiktok.sync_account, account_id)
    except ClipError as e:
        return RedirectResponse(f"{page}?" + urlencode({"error": f"{e.message} {e.hint}".strip()}), 303)
    return RedirectResponse(f"{page}?connected=1", 303)
