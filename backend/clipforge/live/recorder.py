"""Live-Clipping: Ringpuffer laufender Streams (Twitch via streamlink, YouTube via yt-dlp) mit ffmpeg-Segmenten.

„Letzte X Sekunden clippen“ fügt die passenden Segmente verlustfrei zusammen und legt daraus ein Projekt an.
"""
from __future__ import annotations

import csv
import logging
import shutil
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from ..core.config import get_settings
from ..core.errors import ClipError, ErrorCode
from ..sources import ytdlp
from ..sources.url_parser import parse_source
from ..system.binaries import NO_WINDOW, ffmpeg_path

log = logging.getLogger("clipforge.live")
SEGMENT = 4  # Sekunden


@dataclass
class LiveSession:
    id: str
    url: str
    platform: str
    channel: str
    buffer_minutes: int
    dir: Path
    started_at: float = field(default_factory=time.time)
    proc: subprocess.Popen | None = None
    error: str = ""
    clips: list[str] = field(default_factory=list)

    def status(self) -> dict:
        running = self.proc is not None and self.proc.poll() is None
        return {"id": self.id, "url": self.url, "platform": self.platform, "channel": self.channel,
                "buffer_minutes": self.buffer_minutes, "running": running, "error": self.error,
                "buffered_seconds": round(self.buffered_seconds(), 1), "started_at": self.started_at,
                "clips": self.clips}

    def segments(self) -> list[tuple[Path, float]]:
        lst = self.dir / "list.csv"
        if not lst.exists():
            return []
        out = []
        with lst.open(newline="", encoding="utf-8") as f:
            for row in csv.reader(f):
                if len(row) >= 3:
                    p = self.dir / row[0]
                    if p.exists():
                        out.append((p, float(row[2]) - float(row[1])))
        return out

    def buffered_seconds(self) -> float:
        return sum(d for _, d in self.segments())


def _stream_url(url: str) -> tuple[str, str, str]:
    ref = parse_source(url)
    if ref.kind != "live":
        raise ClipError(ErrorCode.INVALID_URL, "Das ist kein Live-Link.",
                        "Beispiele: twitch.tv/<kanal> oder youtube.com/watch?v=… eines laufenden Streams.")
    if ref.platform == "twitch":
        import streamlink
        from streamlink.exceptions import PluginError

        try:
            streams = streamlink.Streamlink().streams(ref.url)
        except PluginError as e:
            raise ClipError(ErrorCode.NETWORK_ERROR, "Twitch-Stream konnte nicht geöffnet werden.", detail=str(e)) from e
        if not streams:
            raise ClipError(ErrorCode.NOT_LIVE, f"{ref.id} ist gerade nicht live.")
        best = streams.get("best")
        return best.url, "twitch", ref.id  # type: ignore[union-attr]
    info = ytdlp.extract_info(ref, extra={"format": "best[protocol^=m3u8]/best"})
    if not info.get("is_live"):
        raise ClipError(ErrorCode.NOT_LIVE, "Dieser YouTube-Stream ist nicht live.")
    return info["url"], "youtube", info.get("channel") or ref.id


class LiveManager:
    def __init__(self) -> None:
        self.sessions: dict[str, LiveSession] = {}
        self._lock = threading.Lock()

    def start(self, url: str, buffer_minutes: int = 10) -> LiveSession:
        stream, platform, channel = _stream_url(url)
        sid = uuid.uuid4().hex[:10]
        d = get_settings().data_dir / "live" / sid
        d.mkdir(parents=True, exist_ok=True)
        wrap = max(10, int(buffer_minutes * 60 / SEGMENT))
        cmd = [ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-nostdin", "-reconnect", "1",
               "-reconnect_streamed", "1", "-i", stream, "-map", "0:v:0?", "-map", "0:a:0?", "-c", "copy", "-f",
               "segment", "-segment_time", str(SEGMENT), "-segment_wrap", str(wrap), "-segment_list", "list.csv",
               "-segment_list_type", "csv", "-segment_list_size", str(wrap), "-reset_timestamps", "1", "seg%05d.ts"]
        proc = subprocess.Popen(cmd, cwd=d, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                creationflags=NO_WINDOW)
        sess = LiveSession(sid, url, platform, channel, buffer_minutes, d, proc=proc)
        with self._lock:
            self.sessions[sid] = sess
        return sess

    def get(self, sid: str) -> LiveSession:
        s = self.sessions.get(sid)
        if not s:
            raise ClipError(ErrorCode.NOT_FOUND, "Live-Sitzung nicht gefunden.")
        if s.proc and s.proc.poll() is not None and not s.error and s.proc.stderr:
            s.error = s.proc.stderr.read().decode(errors="replace")[-800:] or "Stream beendet."
        return s

    def clip_last(self, sid: str, seconds: float) -> Path:
        s = self.get(sid)
        segs = s.segments()
        if not segs:
            raise ClipError(ErrorCode.CONFLICT, "Der Puffer ist noch leer.", "Ein paar Sekunden warten.")
        picked: list[Path] = []
        total = 0.0
        for p, d in reversed(segs):
            picked.insert(0, p)
            total += d
            if total >= seconds:
                break
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        out_dir = get_settings().data_dir / "live" / "clips"
        out_dir.mkdir(parents=True, exist_ok=True)
        tmp_dir = s.dir / f"cut_{stamp}"
        tmp_dir.mkdir()
        for p in picked:  # Kopieren, damit der Ringpuffer sie nicht überschreibt
            shutil.copy2(p, tmp_dir / p.name)
        lst = tmp_dir / "concat.txt"
        lst.write_text("".join(f"file '{p.name}'\n" for p in picked), encoding="utf-8")
        out = out_dir / f"{s.channel}-{stamp}.mp4"
        res = subprocess.run([ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
                              "-i", "concat.txt", "-c", "copy", "-bsf:a", "aac_adtstoasc", "-movflags", "+faststart",
                              str(out)], cwd=tmp_dir, capture_output=True, text=True, creationflags=NO_WINDOW)
        shutil.rmtree(tmp_dir, ignore_errors=True)
        if res.returncode != 0:
            raise ClipError(ErrorCode.RENDER_FAILED, "Live-Clip konnte nicht erstellt werden.", detail=res.stderr)
        s.clips.append(str(out))
        return out

    def stop(self, sid: str, cleanup: bool = True) -> None:
        s = self.get(sid)
        if s.proc and s.proc.poll() is None:
            s.proc.terminate()
            try:
                s.proc.wait(5)
            except subprocess.TimeoutExpired:
                s.proc.kill()
        if cleanup:
            shutil.rmtree(s.dir, ignore_errors=True)
        with self._lock:
            self.sessions.pop(sid, None)

    def stop_all(self) -> None:
        for sid in list(self.sessions):
            try:
                self.stop(sid)
            except ClipError:
                pass


live_manager = LiveManager()
