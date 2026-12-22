"""TikTok-Auswertung. Die lesenden Endpunkte darf auch das LifeOS-Dashboard direkt aus dem Browser abrufen."""
from __future__ import annotations

import asyncio
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlmodel import Session

from ..core.config import get_settings
from ..core.errors import ClipError, ErrorCode
from ..db.session import get_session
from ..social import analytics, tiktok


def allow_dashboard(request: Request, response: Response) -> None:
    """CORS nur für diese Endpunkte: Das Dashboard darf Zahlen lesen, aber nicht den Rest der ClipForge-API."""
    origin = request.headers.get("origin", "")
    if origin in [o.strip().rstrip("/") for o in get_settings().dashboard_origins.split(",") if o.strip()]:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Vary"] = "Origin"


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
            "configured": bool(s.tiktok_client_key and s.tiktok_client_secret)}


@router.post("/login")
def start_login() -> dict:
    return {"url": tiktok.login_url()}


@router.get("/callback/", include_in_schema=False)
async def callback(code: str = "", state: str = "", error: str = "", error_description: str = "") -> RedirectResponse:
    """Rücksprung von TikTok; das Ergebnis zeigt die Auswertungsseite an."""
    try:
        if error or not code:
            raise ClipError(ErrorCode.LOGIN_REQUIRED, "TikTok hat die Anmeldung abgebrochen.",
                            error_description or error)
        account_id = await asyncio.to_thread(tiktok.finish_login, code, state)
        await asyncio.to_thread(tiktok.sync_account, account_id)
    except ClipError as e:
        return RedirectResponse("/tiktok?" + urlencode({"error": f"{e.message} {e.hint}".strip()}), 303)
    return RedirectResponse("/tiktok?connected=1", 303)
