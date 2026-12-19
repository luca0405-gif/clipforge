"""Twitch-VOD-Chat über TwitchDownloaderCLI (MIT, lay295/TwitchDownloader)."""
from __future__ import annotations

import json
import logging
import subprocess
from pathlib import Path

from ..system.binaries import NO_WINDOW, twitch_downloader_path

log = logging.getLogger("clipforge.chat")


def download_chat(vod_id: str, dest: Path, timeout: float = 3600) -> Path | None:
    """Speichert den Chat als JSON. Gibt None zurück, wenn das CLI fehlt (Signal wird dann übersprungen)."""
    cli = twitch_downloader_path()
    if not cli:
        log.info("TwitchDownloaderCLI nicht gefunden – Chat-Signal wird übersprungen.")
        return None
    out = subprocess.run(
        [cli, "chatdownload", "--id", vod_id, "-o", str(dest), "--collision", "Overwrite", "-E"],
        capture_output=True, text=True, timeout=timeout, creationflags=NO_WINDOW,
    )
    if out.returncode != 0 or not dest.exists():
        log.warning("Chat-Download fehlgeschlagen: %s", (out.stderr or out.stdout)[-500:])
        return None
    return dest


def load_messages(path: Path) -> list[dict]:
    """Liest Kommentare als [{t: Sekunden, text: str, emotes: int}]."""
    data = json.loads(path.read_text(encoding="utf-8"))
    msgs = []
    for c in data.get("comments", []):
        t = c.get("content_offset_seconds")
        body = (c.get("message") or {}).get("body", "")
        frags = (c.get("message") or {}).get("fragments") or []
        emotes = sum(1 for f in frags if f.get("emoticon"))
        if t is not None:
            msgs.append({"t": float(t), "text": body, "emotes": emotes})
    return msgs
