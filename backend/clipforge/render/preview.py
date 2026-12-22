"""Live-Vorschau eines Untertitel-Stils: ein einzelnes Standbild mit echter libass-Darstellung und Glas-Pille.

Gerendert wird in halber Ausgabeauflösung (Schrift, Kontur und Pille skalieren relativ zur Breite), damit die
Vorschau beim Verstellen der Optionen in Bruchteilen einer Sekunde neu entsteht.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from ..core.errors import ClipError, ErrorCode
from ..core.paths import fonts_dir
from ..system.binaries import NO_WINDOW, ffmpeg_path
from . import builder
from .captions import STYLES, below_picture, build_ass, build_headline, customize, glass_box, group_words

SAMPLE = "Das war der krasseste Moment im ganzen Stream"
WORD_DUR = 0.32
ACTIVE = 3  # Index des Wortes, das im Standbild gerade gesprochen wird
PREVIEW_SIZES = {"9:16": (540, 960), "1:1": (720, 720), "4:5": (640, 800), "16:9": (960, 540)}


def sample_segments(text: str = SAMPLE) -> list[dict]:
    words = [{"start": i * WORD_DUR, "end": (i + 1) * WORD_DUR - 0.02, "word": w} for i, w in enumerate(text.split())]
    return [{"start": 0.0, "end": words[-1]["end"], "text": text, "words": words}]


def cache_key(params: dict) -> str:
    return hashlib.sha1(json.dumps(params, sort_keys=True, default=str).encode()).hexdigest()[:16]


def render_preview(style_id: str, opts: dict | None, animation: str = "auto", glass_mode: str = "dark",
                   aspect: str = "9:16", background: Path | None = None, cache_dir: Path | None = None,
                   tile: bool = False, layout: str = "crop",
                   headline: str = "") -> bytes:
    """tile=True liefert nur einen Streifen um die Textzeile (für die Stil-Galerie)."""
    if style_id not in STYLES:
        raise ClipError(ErrorCode.INVALID_RANGE, f"Unbekannter Untertitel-Stil {style_id}")
    params = {"s": style_id, "o": opts, "a": animation, "g": glass_mode, "r": aspect, "t": tile, "l": layout, "h": headline,
              "b": [str(background), background.stat().st_mtime] if background and background.exists() else None}
    out = cache_dir / f"{cache_key(params)}.jpg" if cache_dir else None
    if out and out.exists():
        return out.read_bytes()

    style = customize(STYLES[style_id], opts)
    w, h = PREVIEW_SIZES.get(aspect, PREVIEW_SIZES["9:16"])
    segments = sample_segments()
    groups = group_words(segments, 0.0, segments[0]["end"], style)
    whole = layout in ("blur", "fit") and not tile  # ganzes Bild (16:9) in der Mitte
    if whole and (opts or {}).get("position") is None:
        style = below_picture(style, groups, w, h, 16 / 9)
    # Zeitpunkt: Wort ACTIVE wird gesprochen, Einblend-Animationen sind fertig
    words = segments[0]["words"]
    t = words[min(ACTIVE, len(words) - 1)]["start"] + 0.27

    with tempfile.TemporaryDirectory(prefix="cf_prev_") as tmp:
        work = Path(tmp)
        box = glass_box(groups, style, w, h)
        (work / "c.ass").write_text(build_ass(groups, style, w, h, glass_mode, box, animation), encoding="utf-8")
        shutil.copytree(fonts_dir(), work / "fonts", ignore=shutil.ignore_patterns("*.txt"))
        dur = f"{t + 0.2:.2f}"
        if background and background.exists():
            args = ["-loop", "1", "-t", dur, "-i", str(background)]
            graph = [builder.video_chain(builder.LayoutSpec(layout), 1920, 1080, w, h, "[0:v]", "[pic]")[0] + ";[pic]fps=30[bg]"
                     if whole else
                     f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,fps=30[bg]"]
        else:
            args = ["-f", "lavfi", "-t", dur, "-i",
                    f"gradients=s={w}x{h}:c0=0x1d2b64:c1=0x7a2a6b:c2=0x0f766e:n=3:speed=0.0001:seed=7:r=30"]
            graph = ["[0:v]setsar=1[bg]"]
        last = "[bg]"
        if box:
            meta = builder.make_glass_assets(box, work, glass_mode)
            args += ["-loop", "1", "-i", "glass_mask.png", "-loop", "1", "-i", "glass_rim.png",
                     "-loop", "1", "-i", "glass_shadow.png"]
            graph.append(builder.glass_chain(box, meta["pad"], last, "[gl]", "[1:v]", "[2:v]", "[3:v]", glass_mode))
            last = "[gl]"
        crop = ""
        if tile:
            band = round(w * 0.5) // 2 * 2
            center = h * (1 - style.margin_v_ratio) - w * style.size_ratio * 0.6
            if box:
                center = box["y"] + box["h"] / 2
            y0 = int(min(max(0, center - band / 2), h - band))
            crop = f",crop={w}:{band}:0:{y0}"
        if headline.strip() and not tile:
            top = (h - min(h, w * 9 / 16)) / 2 if whole else None
            (work / "h.ass").write_text(build_headline(headline, w, h, top), encoding="utf-8")
            graph.append(f"{last}subtitles=h.ass:fontsdir=fonts[hl]")
            last = "[hl]"
        graph.append(f"{last}subtitles=c.ass:fontsdir=fonts{crop},format=yuvj420p[v]")
        cmd = [ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y", *args, "-filter_complex", ";".join(graph),
               "-map", "[v]", "-ss", f"{t:.2f}", "-frames:v", "1", "-q:v", "3", "p.jpg"]
        proc = subprocess.run(cmd, cwd=work, capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW)
        if proc.returncode != 0 or not (work / "p.jpg").exists():
            raise ClipError(ErrorCode.RENDER_FAILED, "Vorschau konnte nicht gerendert werden.", detail=proc.stderr[-400:])
        data = (work / "p.jpg").read_bytes()
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
    return data
