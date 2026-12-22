"""Agenten-Stand: liest den gemeldeten Stand der Cloud-Agenten aus Git und die Claude-Sitzungen auf diesem PC.

Nur Standardbibliothek, damit agenten_melden.py ohne Installation in jedem Thread läuft.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

ZWEIG = "agenten-status"
DATEI = "agenten.json"
VERALTET = timedelta(hours=3)
REIHENFOLGE = ["wartet", "fehler", "arbeitet", "pausiert", "fertig"]
CLOUD = {
    "working": "arbeitet",
    "blocked": "wartet",
    "review_ready": "wartet",
    "stopped": "pausiert",
    "failed": "fehler",
    "done": "fertig",
}
PC_STATE = {"working": "arbeitet", "blocked": "wartet", "done": "fertig", "failed": "fehler", "stopped": "pausiert"}
PC_STATUS = {"busy": "arbeitet", "waiting": "wartet", "idle": "pausiert"}


class AgentenFehler(Exception):
    """Verständliche Meldung für die Oberfläche."""


def laufe(befehl: list[str], ordner: Path | None = None, eingabe: str | None = None, frist: int = 25) -> str:
    try:
        r = subprocess.run(
            befehl,
            cwd=ordner,
            input=eingabe,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=frist,
            # Nie auf eine Passworteingabe warten, die niemand sieht
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C", "GCM_INTERACTIVE": "never"},
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        raise AgentenFehler("Zeitüberschreitung") from None
    except OSError as e:
        raise AgentenFehler(f"{befehl[0]} lässt sich nicht starten") from e
    if r.returncode:
        raise AgentenFehler((r.stderr or r.stdout).strip()[-1000:] or f"{befehl[0]} meldet Fehler {r.returncode}")
    return r.stdout


def hole_stand(repo: Path, zweig: str = ZWEIG) -> dict | None:
    """Holt den gemeldeten Stand. None, wenn noch nie gemeldet wurde. Der Arbeitsordner bleibt unberührt."""
    if not laufe(["git", "ls-remote", "origin", f"refs/heads/{zweig}"], repo).strip():
        return None
    ref = f"refs/remotes/origin/{zweig}"
    laufe(["git", "fetch", "--quiet", "--no-tags", "origin", f"+refs/heads/{zweig}:{ref}"], repo)
    try:
        return json.loads(laufe(["git", "show", f"{ref}:{DATEI}"], repo))
    except ValueError as e:
        raise AgentenFehler("Der gemeldete Stand ist unlesbar") from e


def aus_threads(threads: list[dict], projekt: str, alt: dict | None, jetzt: datetime) -> dict:
    """Baut den Stand aus der Thread-Liste des Projekts. Texte bleiben stehen, solange sich der Stand nicht ändert."""
    vorher = {a["id"]: a for a in (alt or {}).get("agenten", [])}
    agenten = []
    for t in threads:
        i, stand = t["thread_id"], CLOUD.get(t.get("state", ""), "pausiert")
        v = vorher.get(i, {})
        agenten.append(
            {
                "id": i,
                "name": t.get("title") or "Ohne Titel",
                "stand": stand,
                "text": v.get("text", "") if v.get("stand") == stand else "",
                "seit": t.get("last_activity_at"),
                "link": f"https://claude.ai/code/project/{projekt}?thread={i}",
            }
        )
    return {"gemeldet": jetzt.isoformat(timespec="seconds"), "agenten": agenten}


def mit_thread(alt: dict | None, thread: dict, projekt: str, text: str, jetzt: datetime) -> dict:
    """Ändert nur einen Thread im letzten Stand, alle anderen bleiben."""
    neu = aus_threads([{**thread, "last_activity_at": jetzt.isoformat(timespec="seconds")}], projekt, None, jetzt)
    neu["agenten"][0]["text"] = text
    andere = [a for a in (alt or {}).get("agenten", []) if a["id"] != thread["thread_id"]]
    # „gemeldet“ gilt für die ganze Liste. Eine Einzelmeldung sagt nichts über die anderen Threads.
    return {"gemeldet": (alt or neu)["gemeldet"], "agenten": neu["agenten"] + andere}


def cloud_agenten(repo: Path | None, zweig: str = ZWEIG) -> tuple[list[dict], dict]:
    if repo is None:
        return [], {"gemeldet": None, "fehler": "Der Ordner des Repos ist nicht eingestellt"}
    try:
        stand = hole_stand(repo, zweig)
    except AgentenFehler as e:
        return [], {"gemeldet": None, "fehler": f"Stand nicht abrufbar ({e})"}
    if stand is None:
        return [], {"gemeldet": None, "fehler": "Es wurde noch kein Stand gemeldet"}
    gemeldet = datetime.fromisoformat(stand["gemeldet"])
    alt = datetime.now(UTC) - gemeldet > VERALTET
    fehler = "Die letzte Meldung ist älter als drei Stunden und kann überholt sein" if alt else ""
    return [{**a, "ort": "cloud"} for a in stand["agenten"]], {"gemeldet": stand["gemeldet"], "fehler": fehler}


def pc_agenten() -> tuple[list[dict], dict]:
    """Claude-Code-Sitzungen auf diesem PC (`claude agents --json`)."""
    claude = shutil.which("claude")
    if not claude:
        return [], {"fehler": "Claude Code wurde auf diesem PC nicht gefunden"}
    try:
        roh = json.loads(laufe([claude, "agents", "--json"]))
        return [_pc(s) for s in roh], {"fehler": ""}
    except (AgentenFehler, ValueError, AttributeError, TypeError) as e:
        return [], {"fehler": f"Stand nicht abrufbar ({e})"}


def _pc(s: dict) -> dict:
    stand = PC_STATE.get(s.get("state") or "") or PC_STATUS.get(s.get("status") or "", "pausiert")
    start = s.get("startedAt")
    if isinstance(start, int | float):
        start = datetime.fromtimestamp(start / 1000, UTC).isoformat(timespec="seconds")
    ordner = str(s.get("cwd") or "").replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    return {
        "id": str(s.get("sessionId") or s.get("id") or s.get("pid")),
        "name": s.get("name") or ordner or "Claude-Sitzung",
        "stand": stand,
        "text": str(s.get("waitingFor") or "") if stand == "wartet" else "",
        "seit": None,  # die Liste nennt nur den Start, nicht die letzte Aktivität
        "start": start,
        "ort": "pc",
        "link": "",
    }


def alle(repo: Path | None, zweig: str = ZWEIG) -> dict:
    cloud, cloud_info = cloud_agenten(repo, zweig)
    pc, pc_info = pc_agenten()
    liste = sorted(cloud + pc, key=lambda a: a.get("seit") or a.get("start") or "", reverse=True)
    liste.sort(key=lambda a: REIHENFOLGE.index(a["stand"]))
    return {"cloud": cloud_info, "pc": pc_info, "agenten": liste}
