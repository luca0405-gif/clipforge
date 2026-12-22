from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import agenten  # noqa: E402
import agenten_melden  # noqa: E402
import backend  # noqa: E402

THREADS = [
    {"thread_id": "t1", "title": "Clips finden", "state": "blocked", "last_activity_at": "2026-12-22T10:00:00Z"},
    {"thread_id": "t2", "title": "Dashboard bauen", "state": "working", "last_activity_at": "2026-12-22T11:00:00Z"},
    {"thread_id": "t3", "title": "Fertiges", "state": "done", "last_activity_at": "2026-12-22T12:00:00Z"},
]


def git(ordner: Path, *a: str) -> str:
    return subprocess.run(["git", *a], cwd=ordner, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def klone(tmp_path: Path) -> tuple[Path, Path]:
    git(tmp_path, "init", "--bare", "-b", "main", "fern.git")
    for n in ("cloud", "pc"):
        git(tmp_path, "clone", "fern.git", n)
    (tmp_path / "cloud" / "datei.txt").write_text("unberührt")
    return tmp_path / "cloud", tmp_path / "pc"


@pytest.fixture(autouse=True)
def ohne_claude(monkeypatch):
    monkeypatch.setattr(agenten.shutil, "which", lambda _: None)


def alle_melden(repo, threads=THREADS):
    return agenten_melden.melde(repo, lambda alt, jetzt: agenten.aus_threads(threads, "chan_1", alt, jetzt))


def einen_melden(repo, i, state, text=""):
    t = {"thread_id": i, "state": state, "title": "Einzeln"}
    return agenten_melden.melde(repo, lambda alt, jetzt: agenten.mit_thread(alt, t, "chan_1", text, jetzt))


def test_melden_und_lesen(klone):
    cloud, pc = klone
    assert agenten.alle(pc)["cloud"]["fehler"] == "Es wurde noch kein Stand gemeldet"
    alle_melden(cloud)
    a = agenten.alle(pc)
    assert [(x["id"], x["stand"]) for x in a["agenten"]] == [("t1", "wartet"), ("t2", "arbeitet"), ("t3", "fertig")]
    assert a["agenten"][0]["link"] == "https://claude.ai/code/project/chan_1?thread=t1"
    assert a["cloud"]["fehler"] == "" and a["pc"]["fehler"]
    # Arbeitsordner und Zweig des meldenden Threads bleiben, wie sie waren
    assert git(cloud, "status", "--short") == "?? datei.txt"
    assert git(cloud, "branch", "--list") == ""


def test_einzelmeldung_aendert_nur_diesen_thread(klone):
    cloud, pc = klone
    vorher = alle_melden(cloud)
    einen_melden(pc, "t2", "blocked", "Welche Farbe?")
    a = agenten.alle(cloud)
    assert {x["id"]: x["stand"] for x in a["agenten"]} == {"t1": "wartet", "t2": "wartet", "t3": "fertig"}
    assert a["cloud"]["gemeldet"] == vorher["gemeldet"]
    # Der Text überlebt die nächste Gesamtmeldung, bis sich der Stand ändert
    alle_melden(cloud, [{**THREADS[1], "state": "blocked"}])
    assert agenten.alle(pc)["agenten"][0]["text"] == "Welche Farbe?"
    alle_melden(cloud, [{**THREADS[1], "state": "done"}])
    assert agenten.alle(pc)["agenten"][0]["text"] == ""


def test_gleichzeitige_meldung_geht_nicht_verloren(klone, monkeypatch):
    cloud, pc = klone
    alle_melden(cloud)
    echt, einmal = agenten_melden.hole_stand, []

    def dazwischen(repo, zweig):
        stand = echt(repo, zweig)
        if not einmal:
            einmal.append(1)
            einen_melden(pc, "t9", "working", "vom anderen")
        return stand

    monkeypatch.setattr(agenten_melden, "hole_stand", dazwischen)
    einen_melden(cloud, "t8", "working")
    assert {"t8", "t9"} <= {a["id"] for a in agenten.alle(pc)["agenten"]}


def test_aufruf_mit_antwort_von_list_threads(klone):
    cloud, pc = klone
    skript = Path(agenten_melden.__file__)
    befehl = [sys.executable, str(skript), "--repo", str(cloud), "--projekt", "chan_1"]
    r = subprocess.run(
        [*befehl, "--ohne", "t3"], input=json.dumps({"sessions": THREADS}), text=True, capture_output=True
    )
    assert r.returncode == 0, r.stderr
    r = subprocess.run([*befehl, "--thread", "t1", "done", "Clips finden", ""], text=True, capture_output=True)
    assert r.returncode == 0, r.stderr
    assert {a["id"]: a["stand"] for a in agenten.alle(pc)["agenten"]} == {"t1": "fertig", "t2": "arbeitet"}


def test_alte_meldung_wird_gekennzeichnet(monkeypatch):
    alt = {"gemeldet": "2020-01-01T00:00:00+00:00", "agenten": []}
    monkeypatch.setattr(agenten, "hole_stand", lambda *_: alt)
    assert "überholt" in agenten.cloud_agenten(Path())[1]["fehler"]


@pytest.mark.parametrize(
    ("sitzung", "stand", "text"),
    [
        ({"status": "busy"}, "arbeitet", ""),
        ({"status": "waiting", "waitingFor": "permission"}, "wartet", "permission"),
        ({"status": "idle"}, "pausiert", ""),
        ({"state": "done", "status": "idle"}, "fertig", ""),
        ({"state": "neu", "startedAt": 1766400000000}, "pausiert", ""),
    ],
)
def test_pc_sitzungen(sitzung, stand, text):
    a = agenten._pc({"sessionId": "s", "cwd": "C:\\Clips\\clipforge", **sitzung})
    assert (a["name"], a["stand"], a["text"], a["seit"]) == ("clipforge", stand, text, None)


class Liste:
    def __init__(self):
        self.x = [{"id": 1, "titel": "A", "stand": "freigeben"}, {"id": 2, "titel": "B", "stand": "abnehmen"}]
        self.getan = []

    def liste(self):
        return self.x

    def aktion(self, id, aktion):
        self.getan.append((id, aktion))


def client(**e) -> TestClient:
    app = FastAPI()
    backend.einbauen(app, backend.Einstellungen(**e))
    return TestClient(app, base_url="http://127.0.0.1:8000")


EIGEN = {"origin": "http://127.0.0.1:8000"}


def test_auftraege_nur_aus_dem_dashboard():
    liste = Liste()
    c = client(auftraege=liste)
    for h in ({}, {"origin": "https://boese.example"}, {"origin": "null"}, {"origin": "http://127.0.0.1:9999"}):
        assert c.post("/neu/api/auftraege/1/freigeben", headers=h).status_code == 403
    assert c.get("/neu/api/auftraege", headers={"host": "boese.example:8000"}).status_code == 403
    assert liste.getan == []
    assert c.post("/neu/api/auftraege/1/freigeben", headers=EIGEN).json() == {"ok": True}
    assert c.post("/neu/api/auftraege/2/freigeben", headers=EIGEN).status_code == 409
    assert c.post("/neu/api/auftraege/2/abnehmen", headers=EIGEN).status_code == 200
    assert c.post("/neu/api/auftraege/9/abnehmen", headers=EIGEN).status_code == 404
    assert c.post("/neu/api/auftraege/1/loeschen", headers=EIGEN).status_code == 422
    assert liste.getan == [("1", "freigeben"), ("2", "abnehmen")]


def test_ohne_anbindung_ehrlich_leer():
    c = client()
    assert c.get("/neu/api/auftraege").json() == {"verbunden": False, "auftraege": []}
    assert c.get("/neu/api/einnahmen").json() == {"verbunden": False}
    assert c.post("/neu/api/clipforge/start", headers=EIGEN).status_code == 503
    assert c.get("/neu/").status_code == 200


def test_panel_ist_aktuelle_kopie():
    wurzel = Path(__file__).resolve().parents[2]
    kopie = wurzel / "lifeos-dashboard" / "web" / "clipforge-panel.js"
    assert kopie.read_bytes() == (wurzel / "frontend" / "public" / "clipforge-panel.js").read_bytes()
