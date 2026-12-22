"""Meldet den Stand aller Projekt-Threads ins Repo, damit das Dashboard ihn anzeigen kann.

Aufruf aus einem Klon des Repos. Auf der Standardeingabe steht die Antwort von `list_threads`:

    python lifeos-dashboard/agenten_melden.py --projekt chan_… --text cmsg_… "Schneidet gerade Clip 3 von 5" < threads.json

Geschrieben wird nur die Datei agenten.json auf dem Zweig `agenten-status`. Arbeitsordner und aktueller Zweig bleiben
unberührt, es wird nie erzwungen (kein force push).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from agenten import DATEI, ZWEIG, AgentenFehler, aus_threads, hole_stand, laufe

NAME = ["-c", "user.name=LifeOS Agenten", "-c", "user.email=agenten@lifeos.invalid"]


def melde(repo: Path, threads: list[dict], projekt: str, texte: dict[str, str], zweig: str = ZWEIG) -> dict:
    for versuch in range(3):
        alt = hole_stand(repo, zweig)
        stand = aus_threads(threads, projekt, texte, alt, datetime.now(UTC))
        inhalt = json.dumps(stand, ensure_ascii=False, indent=1) + "\n"
        blob = laufe(["git", "hash-object", "-w", "--stdin"], repo, inhalt).strip()
        baum = laufe(["git", "mktree"], repo, f"100644 blob {blob}\t{DATEI}\n").strip()
        eltern = ["-p", f"refs/remotes/origin/{zweig}"] if alt else []
        commit = laufe(["git", *NAME, "commit-tree", baum, *eltern, "-m", "Agenten-Stand"], repo).strip()
        try:
            laufe(["git", "push", "--quiet", "origin", f"{commit}:refs/heads/{zweig}"], repo, frist=60)
            return stand
        except AgentenFehler as e:
            # Ein anderer Thread war schneller: neu aufsetzen. Jeder andere Fehler wird gemeldet.
            if versuch == 2 or not any(w in str(e) for w in ("rejected", "fetch first", "non-fast-forward")):
                raise
    raise AssertionError("unerreichbar")


def main() -> int:
    p = argparse.ArgumentParser(description="Stand der Projekt-Threads fürs LifeOS-Dashboard melden")
    p.add_argument("--projekt", required=True, help="Projekt-Kennung (chan_…)")
    p.add_argument("--text", nargs=2, action="append", default=[], metavar=("THREAD", "TEXT"))
    p.add_argument("--repo", type=Path, default=Path(__file__).resolve().parent)
    p.add_argument("--zweig", default=ZWEIG)
    a = p.parse_args()
    try:
        roh = json.load(sys.stdin)
        threads = roh["threads"] if isinstance(roh, dict) else roh
        stand = melde(a.repo, threads, a.projekt, dict(a.text), a.zweig)
    except (AgentenFehler, ValueError, KeyError) as e:
        print(f"Nicht gemeldet: {e}", file=sys.stderr)
        return 1
    print(f"{len(stand['agenten'])} Agenten gemeldet")
    return 0


if __name__ == "__main__":
    sys.exit(main())
