"""Schnittstelle des neuen LifeOS-Dashboards (FastAPI).

Einbau ins bestehende Dashboard:

    from backend import Einstellungen, einbauen
    einbauen(app, Einstellungen(clipforge=Path(r"C:\\Clips\\clipforge"), auftraege=MeineAuftraege()))

Danach liegt die neue Oberfläche unter /neu/, das bisherige Dashboard bleibt unverändert erreichbar.
Zum Ausprobieren ohne Dashboard: `python backend.py` (http://127.0.0.1:8000/neu/).
"""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol
from urllib.parse import urlsplit

import agenten
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles

HIER = Path(__file__).resolve().parent
Aktion = Literal["freigeben", "ablehnen", "abnehmen"]


class Auftraege(Protocol):
    """Anbindung an die vorhandene Auftragsliste.

    liste() liefert Einträge mit id, titel, text, stand (freigeben | arbeit | abnehmen | erledigt), schritte, am.
    aktion() wird nur aufgerufen, wenn Luca im Dashboard auf den Knopf drückt.
    """

    def liste(self) -> list[dict]: ...
    def aktion(self, id: str, aktion: Aktion) -> None: ...


@dataclass
class Einstellungen:
    clipforge: Path | None = None  # Ordner von ClipForge, zugleich das Repo mit dem Agenten-Stand
    auftraege: Auftraege | None = None  # None: Die Oberfläche zeigt die bisherige Auftragsseite
    einnahmen: Callable[[], dict] | None = None  # None: „noch nicht verbunden“
    adressen: tuple[str, ...] = ("127.0.0.1", "localhost")
    agenten_zweig: str = agenten.ZWEIG
    agenten_pause: float = 55  # Sekunden, in denen der Agenten-Stand nicht neu geholt wird


def _start_befehl(ordner: Path) -> list[str]:
    skript = str(ordner / "scripts" / "start.ps1")
    return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", skript, "-NoBrowser"]


def create_router(e: Einstellungen) -> APIRouter:
    def nur_dashboard(request: Request) -> None:
        # Der Server hat keine Anmeldung. Ohne diese Prüfung könnte jede fremde Webseite im selben Browser Aufträge
        # freigeben (POST ohne Vorabfrage) oder per DNS-Rebinding mitlesen.
        host = request.headers.get("host", "")
        if urlsplit(f"//{host}").hostname not in e.adressen:
            raise HTTPException(403, "Unbekannte Adresse")
        if request.method != "GET" and urlsplit(request.headers.get("origin", "")).netloc != host:
            raise HTTPException(403, "Nur aus dem Dashboard erlaubt")

    r = APIRouter(dependencies=[Depends(nur_dashboard)])
    schloss = threading.Lock()
    zuletzt: tuple[float, dict] | None = None

    @r.get("/agenten")
    def get_agenten() -> dict:
        nonlocal zuletzt
        with schloss:  # mehrere offene Fenster lösen nur einen Abruf aus
            if zuletzt is None or time.monotonic() - zuletzt[0] > e.agenten_pause:
                stand = agenten.alle(e.clipforge, e.agenten_zweig)
                zuletzt = (time.monotonic(), stand)
            return zuletzt[1]

    @r.get("/auftraege")
    def get_auftraege() -> dict:
        if e.auftraege is None:
            return {"verbunden": False, "auftraege": []}
        return {"verbunden": True, "auftraege": e.auftraege.liste()}

    @r.post("/auftraege/{id}/{aktion}")
    def post_auftrag(id: str, aktion: Aktion) -> dict:
        if e.auftraege is None:
            raise HTTPException(404, "Aufträge sind noch nicht verbunden")
        a = next((x for x in e.auftraege.liste() if str(x["id"]) == id), None)
        if a is None:
            raise HTTPException(404, "Diesen Auftrag gibt es nicht mehr")
        if a["stand"] != ("abnehmen" if aktion == "abnehmen" else "freigeben"):
            raise HTTPException(409, "Der Auftrag hat sich inzwischen geändert")
        e.auftraege.aktion(id, aktion)
        return {"ok": True}

    @r.get("/einnahmen")
    def get_einnahmen() -> dict:
        return e.einnahmen() if e.einnahmen else {"verbunden": False}

    @r.post("/clipforge/start")
    def start_clipforge() -> dict:
        if e.clipforge is None or not (e.clipforge / "scripts" / "start.ps1").is_file():
            raise HTTPException(503, "ClipForge wurde auf diesem PC nicht gefunden")
        if sys.platform != "win32":
            raise HTTPException(501, "ClipForge lässt sich nur unter Windows von hier starten")
        subprocess.Popen(
            _start_befehl(e.clipforge),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return {"ok": True}

    return r


def einbauen(app: FastAPI, e: Einstellungen, pfad: str = "/neu") -> None:
    app.include_router(create_router(e), prefix=f"{pfad}/api")
    app.mount(pfad, StaticFiles(directory=HIER / "web", html=True), name="lifeos-neu")


if __name__ == "__main__":
    import uvicorn

    app = FastAPI(title="LifeOS")
    einbauen(app, Einstellungen(clipforge=HIER.parent))
    uvicorn.run(app, host="127.0.0.1", port=8000)
