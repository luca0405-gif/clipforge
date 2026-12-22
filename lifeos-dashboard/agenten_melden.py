"""Meldet den Stand der Projekt-Threads ins Repo, damit das Dashboard ihn anzeigen kann.

Alle Threads, mit der Antwort von `list_threads` auf der Standardeingabe:

    python lifeos-dashboard/agenten_melden.py --projekt chan_… --ohne cmsg_… < threads.json

Nur der eigene Thread, direkt bei einer Änderung (working, blocked, review_ready, done, failed, stopped):

    python lifeos-dashboard/agenten_melden.py --projekt chan_… --thread cmsg_… blocked "Clips hochladen" "Welcher Clip zuerst?"

Geschrieben wird nur die Datei agenten.json auf dem Zweig `agenten-status`. Arbeitsordner und aktueller Zweig bleiben
unberührt, es wird nie erzwungen (kein force push).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from agenten import CLOUD, DATEI, ZWEIG, AgentenFehler, aus_threads, hole_stand, laufe, mit_thread

NAME = ["-c", "user.name=LifeOS Agenten", "-c", "user.email=agenten@lifeos.invalid"]


def melde(repo: Path, baue: Callable[[dict | None, datetime], dict], zweig: str = ZWEIG) -> dict:
    """`baue` macht aus dem letzten Stand den neuen. Kommt ein anderer Thread dazwischen, läuft es erneut."""
    for versuch in range(3):
        alt = hole_stand(repo, zweig)
        stand = baue(alt, datetime.now(UTC))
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
    p.add_argument("--thread", nargs=4, metavar=("THREAD", "STAND", "TITEL", "TEXT"), help="nur diesen Thread melden")
    p.add_argument(
        "--ohne", action="append", default=[], metavar="THREAD", help="Thread weglassen, z. B. den meldenden"
    )
    p.add_argument("--repo", type=Path, default=Path(__file__).resolve().parent)
    p.add_argument("--zweig", default=ZWEIG)
    a = p.parse_args()
    try:
        if a.thread:
            i, zustand, titel, text = a.thread
            if zustand not in CLOUD:
                p.error(f"STAND muss einer von {', '.join(CLOUD)} sein")
            thread = {"thread_id": i, "state": zustand, "title": titel}
            stand = melde(a.repo, lambda alt, jetzt: mit_thread(alt, thread, a.projekt, text, jetzt), a.zweig)
        else:
            threads = [t for t in json.load(sys.stdin)["sessions"] if t["thread_id"] not in a.ohne]
            stand = melde(a.repo, lambda alt, jetzt: aus_threads(threads, a.projekt, alt, jetzt), a.zweig)
    except (AgentenFehler, ValueError, KeyError) as e:
        print(f"Nicht gemeldet: {e}", file=sys.stderr)
        return 1
    print(f"Gemeldet, {len(stand['agenten'])} Agenten in der Liste")
    return 0


if __name__ == "__main__":
    sys.exit(main())
