"""Baut ffmpeg-Filtergraphen für Formate, Layouts, Glas-Untertitel und Qualitäts-Presets."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..core.errors import ClipError, ErrorCode

ASPECTS = {"16:9": (16, 9), "9:16": (9, 16), "1:1": (1, 1), "4:5": (4, 5)}
LAYOUTS = ("fit", "blur", "crop", "track", "split")
SCALE_FLAGS = "lanczos+accurate_rnd+full_chroma_int"


def output_size(aspect: str, src_w: int, src_h: int, uhd: bool = False) -> tuple[int, int]:
    """Ausgabeauflösung: Querformat in Quellauflösung (bis 4K), Hochformat 1080×1920, Quadrat 1080 bzw. 1440.

    uhd=True liefert Hoch-/Quadrat-/4:5-Formate in 2160er-Breite (YouTube Shorts: 4K-Uploads erhalten den
    hochwertigeren VP9/AV1-Encode, auch bei Wiedergabe in 1080p).
    """
    if aspect not in ASPECTS:
        raise ClipError(ErrorCode.INVALID_RANGE, f"Unbekanntes Seitenverhältnis {aspect}")
    if uhd and aspect != "16:9":
        return {"9:16": (2160, 3840), "4:5": (2160, 2700), "1:1": (2160, 2160)}[aspect]
    if aspect == "16:9":
        h = min(2160, max(360, src_h or 1080))
        h = 2160 if h > 1440 else 1440 if h > 1080 else 1080 if h > 720 else 720
        return h * 16 // 9 // 2 * 2, h
    if aspect == "9:16":
        return 1080, 1920
    if aspect == "4:5":
        return 1080, 1350
    side = 1440 if src_h >= 1440 else 1080
    return side, side


@dataclass
class Rect:
    x: float
    y: float
    w: float
    h: float

    @classmethod
    def of(cls, d: dict | None, default: Rect | None = None) -> Rect:
        if not d:
            return default or cls(0, 0, 1, 1)
        r = cls(float(d["x"]), float(d["y"]), float(d["w"]), float(d["h"]))
        r.w = min(max(r.w, 0.02), 1.0)
        r.h = min(max(r.h, 0.02), 1.0)
        r.x = min(max(r.x, 0.0), 1.0 - r.w)
        r.y = min(max(r.y, 0.0), 1.0 - r.h)
        return r

    def px(self, sw: int, sh: int) -> tuple[int, int, int, int]:
        w = max(2, int(self.w * sw) // 2 * 2)
        h = max(2, int(self.h * sh) // 2 * 2)
        return w, h, int(self.x * sw), int(self.y * sh)


def _cover_crop(src_w: int, src_h: int, ow: int, oh: int, cx: float = 0.5, cy: float = 0.5) -> tuple[int, int, int, int]:
    """Größter Ausschnitt mit Zielseitenverhältnis, zentriert um (cx, cy)."""
    target = ow / oh
    if src_w / src_h > target:
        h = src_h
        w = int(src_h * target) // 2 * 2
    else:
        w = src_w
        h = int(src_w / target) // 2 * 2
    x = int(min(max(cx * src_w - w / 2, 0), src_w - w))
    y = int(min(max(cy * src_h - h / 2, 0), src_h - h))
    return w, h, x, y


@dataclass
class LayoutSpec:
    layout: str = "crop"
    content: dict | None = None  # Bildausschnitt (normiert) – Zoom/Region
    focus_x: float = 0.5  # Crop-Zentrum (manuell)
    focus_y: float = 0.5
    facecam: dict | None = None  # Facecam-Rechteck (split)
    facecam_ratio: float = 0.4  # Anteil der Höhe für die Facecam (split)
    facecam_top: bool = True
    track: list[dict] = field(default_factory=list)  # Keyframes [{t, cx, cy}]
    fps: float = 60.0  # Bildrate der Quelle: so oft bewegt sich der Ausschnitt beim Verfolgen


def video_chain(spec: LayoutSpec, src_w: int, src_h: int, ow: int, oh: int, src_label: str,
                out_label: str) -> tuple[str, str | None]:
    """Gibt (Filter-String, sendcmd-Datei-Inhalt oder None) zurück."""
    if spec.layout not in LAYOUTS:
        raise ClipError(ErrorCode.INVALID_RANGE, f"Unbekanntes Layout {spec.layout}")
    c = Rect.of(spec.content)
    cw, ch, cx0, cy0 = c.px(src_w, src_h)
    pre = f"{src_label}crop={cw}:{ch}:{cx0}:{cy0}," if spec.content else f"{src_label}"
    sw, sh = (cw, ch) if spec.content else (src_w, src_h)
    sc = f"flags={SCALE_FLAGS}"

    if spec.layout == "fit":
        return (f"{pre}scale={ow}:{oh}:force_original_aspect_ratio=decrease:{sc},"
                f"pad={ow}:{oh}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1{out_label}", None)

    if spec.layout == "blur":
        # Hintergrund: Cover-Ausschnitt, stark weichgezeichnet und leicht abgedunkelt (Blur bei 1/4 Größe)
        return (f"{pre}split=2[bgsrc][fgsrc];"
                f"[bgsrc]scale={ow // 4}:{oh // 4}:force_original_aspect_ratio=increase,crop={ow // 4}:{oh // 4},"
                f"gblur=sigma=12,eq=brightness=-0.08:saturation=1.25,scale={ow}:{oh}:{sc}[bg];"
                f"[fgsrc]scale={ow}:{oh}:force_original_aspect_ratio=decrease:{sc}[fg];"
                f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1{out_label}", None)

    if spec.layout == "crop":
        w, h, x, y = _cover_crop(sw, sh, ow, oh, spec.focus_x, spec.focus_y)
        return f"{pre}crop={w}:{h}:{x}:{y},scale={ow}:{oh}:{sc},setsar=1{out_label}", None

    if spec.layout == "track":
        w, h, x, y = _cover_crop(sw, sh, ow, oh, spec.focus_x, spec.focus_y)
        cmds = _track_cmds(spec.track, sw, sh, w, h, min(60.0, spec.fps)) if spec.track else None
        return (f"{pre}sendcmd=f=track.cmd,crop@trk={w}:{h}:{x}:{y},scale={ow}:{oh}:{sc},setsar=1{out_label}"
                if cmds else f"{pre}crop={w}:{h}:{x}:{y},scale={ow}:{oh}:{sc},setsar=1{out_label}"), cmds

    # split: Facecam + Inhalt übereinander
    if not spec.facecam:
        raise ClipError(ErrorCode.INVALID_RANGE, "Für das Facecam-Layout bitte den Facecam-Bereich markieren.")
    fh_out = int(oh * min(max(spec.facecam_ratio, 0.2), 0.6)) // 2 * 2
    ch_out = oh - fh_out
    f = Rect.of(spec.facecam)
    fw, fh, fx, fy = f.px(src_w, src_h)
    # Facecam auf Zielverhältnis zuschneiden (Cover)
    fcw, fch, fcx, fcy = _cover_crop(fw, fh, ow, fh_out)
    # Inhalt: Cover-Ausschnitt aus Content-Rect (oder ganzem Bild) um focus_x
    iw, ih, ix, iy = _cover_crop(sw, sh, ow, ch_out, spec.focus_x, spec.focus_y)
    top, bottom = ("[cam]", "[main]") if spec.facecam_top else ("[main]", "[cam]")
    return (f"{src_label}split=2[s1][s2];"
            f"[s1]crop={fw}:{fh}:{fx}:{fy},crop={fcw}:{fch}:{fcx}:{fcy},scale={ow}:{fh_out}:{sc}[cam];"
            f"[s2]{pre.removeprefix(src_label)}crop={iw}:{ih}:{ix}:{iy},scale={ow}:{ch_out}:{sc}[main];"
            f"{top}{bottom}vstack=inputs=2,setsar=1{out_label}", None)


def _track_cmds(track: list[dict], sw: int, sh: int, w: int, h: int, rate: float = 60.0) -> str:
    """Interpoliert Gesichts-Keyframes zu sendcmd-Befehlen für crop@trk (x/y)."""
    if not track:
        return ""
    keys = sorted(track, key=lambda k: k["t"])
    end = keys[-1]["t"]
    lines = []
    j = 0
    for i in range(int(end * rate + 1e-6) + 1):
        t = i / rate
        while j + 1 < len(keys) and keys[j + 1]["t"] <= t + 1e-6:
            j += 1
        a = keys[j]
        b = keys[j + 1] if j + 1 < len(keys) else a
        span = max(1e-6, b["t"] - a["t"])
        k = min(1.0, max(0.0, (t - a["t"]) / span)) if b is not a else 0.0
        if abs(b["cx"] - a["cx"]) + abs(b["cy"] - a["cy"]) > 0.2:
            k = 0.0  # Szenenwechsel: zum Zeitpunkt der nächsten Marke springen, nicht reißschwenken
        cx = a["cx"] + (b["cx"] - a["cx"]) * k
        cy = a["cy"] + (b["cy"] - a["cy"]) * k
        x = int(min(max(cx * sw - w / 2, 0), sw - w))
        y = int(min(max(cy * sh - h * 0.42, 0), sh - h))  # Gesicht leicht über der Mitte
        lines.append(f"{t:.3f} crop@trk x {x}, crop@trk y {y};")
    return "\n".join(lines) + "\n"


def make_glass_assets(box: dict, workdir, mode: str = "dark") -> dict:
    """Erzeugt Maske, Schatten und Randlicht der Glas-Pille einmalig als PNG (OpenCV, antialiased)."""
    import cv2
    import numpy as np

    w, h, r = box["w"], box["h"], box["radius"]
    ss = 4  # Supersampling für glatte Kanten
    big = np.zeros((h * ss, w * ss), np.uint8)
    _rounded(big, 0, 0, w * ss, h * ss, r * ss, 255, cv2)
    mask = cv2.resize(big, (w, h), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(workdir / "glass_mask.png"), mask)

    # Randlicht: 1,5 px Kontur, oben links heller (Specular), unten schwach
    inner = np.zeros_like(big)
    bw = int(1.5 * ss)
    _rounded(inner, bw, bw, w * ss - 2 * bw, h * ss - 2 * bw, max(1, r * ss - bw), 255, cv2)
    ring = cv2.resize(cv2.subtract(big, inner), (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    spec = 0.35 + 0.65 * np.clip(1.15 - (yy / h) * 0.9 - (xx / w) * 0.35, 0, 1)
    rim_a = np.clip(ring * spec * (0.85 if mode == "dark" else 0.95), 0, 1)
    # Innerer Glanz am oberen Rand (weicher Verlauf, nur oberes Viertel)
    sheen = np.clip(1 - yy / (h * 0.45), 0, 1) ** 2 * 0.10 * (mask.astype(np.float32) / 255)
    alpha = np.clip(rim_a + sheen, 0, 1)
    rim = np.dstack([np.full((h, w), 255, np.uint8)] * 3 + [(alpha * 255).astype(np.uint8)])
    cv2.imwrite(str(workdir / "glass_rim.png"), rim)

    # Weicher Schatten (gepolstert), damit die Pille über dem Bild schwebt
    pad = max(8, h // 3)
    sh = np.zeros((h + 2 * pad, w + 2 * pad), np.uint8)
    _rounded(sh, pad, pad + pad // 4, w, h, r, 255, cv2)
    sh = cv2.GaussianBlur(sh, (0, 0), pad / 2.5)
    shadow = np.dstack([np.zeros_like(sh)] * 3 + [(sh.astype(np.float32) * 0.28).astype(np.uint8)])
    cv2.imwrite(str(workdir / "glass_shadow.png"), shadow)
    return {"pad": pad}


def _rounded(img, x: int, y: int, w: int, h: int, r: int, val: int, cv2) -> None:
    r = int(min(r, w // 2, h // 2))
    cv2.rectangle(img, (x + r, y), (x + w - r - 1, y + h - 1), val, -1)
    cv2.rectangle(img, (x, y + r), (x + w - 1, y + h - r - 1), val, -1)
    for cx, cy in ((x + r, y + r), (x + w - r - 1, y + r), (x + r, y + h - r - 1), (x + w - r - 1, y + h - r - 1)):
        cv2.circle(img, (cx, cy), r, val, -1, lineType=cv2.LINE_AA)


def glass_chain(box: dict, pad: int, in_label: str, out_label: str, mask_in: str, rim_in: str, shadow_in: str,
                mode: str = "dark") -> str:
    """Apple-Glass-Pille: Hintergrund darunter weichzeichnen, aufhellen, sättigen, tönen; Schatten + Randlicht."""
    x, y, w, h = box["x"], box["y"], box["w"], box["h"]
    enable = "+".join(f"between(t,{a},{b})" for a, b in box["windows"]) or "0"
    # Dunkles Glas für helle Schrift, helles Glas für dunkle Schrift
    tint, bright = ("black@0.24", "-0.04") if mode == "dark" else ("white@0.42", "0.06")
    return (
        f"{in_label}split=2[gl_base][gl_src];"
        f"[gl_src]crop={w}:{h}:{x}:{y},scale={max(2, w // 4)}:{max(2, h // 4)},gblur=sigma=5,"
        f"scale={w}:{h}:flags=bicubic,eq=brightness={bright}:saturation=1.7,"
        f"drawbox=x=0:y=0:w={w}:h={h}:color={tint}:t=fill,format=rgba[gl_body];"
        f"{mask_in}format=gray[gl_mask];[gl_body][gl_mask]alphamerge[gl_pill];"
        f"[gl_base]{shadow_in}overlay={x - pad}:{y - pad}:shortest=1:enable='{enable}'[gl_s];"
        f"[gl_s][gl_pill]overlay={x}:{y}:shortest=1:enable='{enable}'[gl_p];"
        f"[gl_p]{rim_in}overlay={x}:{y}:shortest=1:enable='{enable}'{out_label}"
    )


QUALITY = {
    # Maximal: x264 slow CRF 16 – bester Detailerhalt; Hardware-Encoder nur in high/fast (oder explizit gewählt)
    # aq-mode=3 schützt dunkle Flächen (Gaming/Streams) vor Banding, psy-rd hält Kanten/Körnung
    "max": {"x264": ["-preset", "slow", "-crf", "16", "-profile:v", "high", "-tune", "film",
                     "-x264-params", "aq-mode=3:aq-strength=0.9:psy-rd=1.0,0.15:deblock=-1,-1:rc-lookahead=60"],
            # NVENC Maximal: langsamstes Preset, Zwei-Pass in voller Auflösung, Lookahead, AQ, B-Frames als Referenz
            "nvenc": ["-preset", "p7", "-tune", "hq", "-rc", "vbr", "-cq", "17", "-b:v", "0", "-maxrate", "80M",
                      "-bufsize", "160M", "-multipass", "fullres", "-rc-lookahead", "32", "-spatial-aq", "1",
                      "-temporal-aq", "1", "-aq-strength", "8", "-b_ref_mode", "middle", "-profile:v", "high"],
            "qsv": ["-preset", "veryslow", "-global_quality", "17", "-look_ahead_depth", "40", "-extbrc", "1"],
            "amf": ["-quality", "quality", "-rc", "cqp", "-qp_i", "16", "-qp_p", "18", "-qp_b", "20"],
            "audio": ["-c:a", "aac", "-b:a", "384k", "-ar", "48000", "-ac", "2"]},
    "high": {"x264": ["-preset", "medium", "-crf", "18", "-profile:v", "high"],
             "nvenc": ["-preset", "p6", "-tune", "hq", "-rc", "vbr", "-cq", "19", "-b:v", "0", "-spatial-aq", "1"],
             "qsv": ["-preset", "slower", "-global_quality", "19"],
             "amf": ["-quality", "quality", "-rc", "cqp", "-qp_i", "18", "-qp_p", "20"],
             "audio": ["-c:a", "aac", "-b:a", "256k", "-ar", "48000"]},
    "fast": {"x264": ["-preset", "veryfast", "-crf", "20"],
             "nvenc": ["-preset", "p4", "-rc", "vbr", "-cq", "21", "-b:v", "0"],
             "qsv": ["-preset", "fast", "-global_quality", "21"],
             "amf": ["-quality", "speed", "-rc", "cqp", "-qp_i", "21", "-qp_p", "23"],
             "audio": ["-c:a", "aac", "-b:a", "192k", "-ar", "48000"]},
}


def encoder_args(quality: str, encoder: str, fps: float = 30.0) -> list[str]:
    """Upload-konforme Ausgabe nach YouTube-Empfehlung: H.264 High, 4:2:0, BT.709 (TV-Range), konstante Bildrate,
    geschlossene GOP mit Keyframe alle 0,5 s, 2 B-Frames, AAC-LC 48 kHz Stereo, moov-Atom vorne."""
    q = QUALITY.get(quality, QUALITY["max"])
    fam = {"libx264": "x264", "h264_nvenc": "nvenc", "h264_qsv": "qsv", "h264_amf": "amf"}[encoder]
    gop = max(1, round(fps / 2))
    gop_args = ["-g", str(gop), "-bf", "2"]
    if fam == "x264":
        gop_args += ["-keyint_min", str(gop), "-sc_threshold", "0", "-flags", "+cgop"]
    elif fam == "nvenc":
        gop_args += ["-strict_gop", "1", "-no-scenecut", "1", "-forced-idr", "1"]
    return ["-c:v", encoder, *q[fam], *gop_args, "-fps_mode", "cfr", "-pix_fmt", "yuv420p",
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
            *q["audio"], "-movflags", "+faststart"]


def output_fps(src_fps: float) -> str:
    """Quell-Bildrate beibehalten (inkl. 29,97/59,94), maximal 60 – alle drei Plattformen spielen 60 fps aus."""
    f = src_fps or 30.0
    if f > 60.5:
        return "60"
    for exact, ntsc in ((60, "60000/1001"), (30, "30000/1001"), (24, "24000/1001")):
        if abs(f - exact * 1000 / 1001) < 0.02:
            return ntsc
    return f"{round(f, 3):g}"


def upscale_factor(spec: LayoutSpec, src_w: int, src_h: int, ow: int, oh: int) -> float:
    """Wie stark der Hauptinhalt vergrößert wird (1.0 = 1:1-Pixel)."""
    c = Rect.of(spec.content)
    cw, ch = (c.px(src_w, src_h)[:2]) if spec.content else (src_w, src_h)
    if spec.layout in ("fit", "blur"):
        return min(ow / max(1, cw), oh / max(1, ch))
    if spec.layout == "split":
        return ow / max(1, min(cw, ch * ow / max(1, oh * (1 - spec.facecam_ratio))))
    return max(ow / max(1, cw), oh / max(1, ch))  # crop/track füllen das Bild


def sharpen_filter(factor: float) -> str | None:
    """Contrast Adaptive Sharpening nach Hochskalierung – gleicht Lanczos-Weichheit aus, ohne Halos."""
    if factor <= 1.15:
        return None
    return f"cas=strength={min(0.6, 0.18 + 0.22 * (factor - 1.15)):.2f}"


HDR_TRANSFERS = {"smpte2084", "arib-std-b67"}


def tonemap_chain(in_label: str, out_label: str, transfer: str = "smpte2084") -> str:
    """HDR (PQ/HLG, BT.2020) → SDR BT.709 per Hable-Tonemapping, damit Farben nach dem Upload nicht ausgewaschen sind.

    Eingangs-Farbraum wird explizit gesetzt: ffmpeg 9 reicht die Farbangaben aus dem Container nicht immer bis
    zu den Frames durch, zscale bräche dann mit „no path between colorspaces“ ab (daher setparams).
    """
    tin = "arib-std-b67" if transfer in ("arib-std-b67", "HLG", "hlg") else "smpte2084"
    return (f"{in_label}setparams=color_primaries=bt2020:color_trc={tin}:colorspace=bt2020nc:range=tv,"
            "zscale=t=linear:npl=100,format=gbrpf32le,"
            "zscale=p=bt709,tonemap=hable:desat=0,"
            f"zscale=t=bt709:m=bt709:r=tv,format=yuv420p10le{out_label}")


LOUDNESS = "I=-14:TP=-1.0:LRA=11"  # Social-Media-Ziel (YouTube/TikTok/Instagram normalisieren auf ca. −14 LUFS)


def volume_filter(volume: float) -> str:
    """Über 1 fängt ein Limiter Spitzen bei −1 dBFS ab, sonst verzerrt es."""
    return f"volume={volume:.3f}" + (",alimiter=limit=0.891:level=false:latency=true" if volume > 1 else "")


def audio_chain(src_label: str, out_label: str, duration: float, normalize: bool,
                measured: dict | None = None, soxr: bool = True, volume: float = 1.0) -> str:
    """Fades gegen Knackser + Lautheitsnormalisierung + gewünschte Lautstärke (1 = unverändert, 0 = stumm).

    Mit Messwerten aus loudnorm-Pass 1 wird linear normalisiert (kein Pumpen, Dynamik bleibt erhalten);
    ohne Messwerte dynamischer Single-Pass als Rückfall.
    """
    fade_out = max(0.0, duration - 0.04)
    rs = "aresample=48000:resampler=soxr:precision=28" if soxr else "aresample=48000"
    chain = f"{src_label}{rs},afade=t=in:d=0.03,afade=t=out:st={fade_out:.3f}:d=0.04"
    if normalize:
        if measured:
            chain += (f",loudnorm={LOUDNESS}:measured_I={measured['input_i']}:measured_TP={measured['input_tp']}"
                      f":measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}"
                      f":offset={measured['target_offset']}:linear=true")
        else:
            chain += f",loudnorm={LOUDNESS}"
        chain += f",{rs}"  # loudnorm arbeitet intern mit 192 kHz
    if volume != 1:
        chain += f",{volume_filter(volume)}"
    return chain + out_label


def describe(settings: dict[str, Any]) -> LayoutSpec:
    return LayoutSpec(
        layout=settings.get("layout", "crop"),
        content=settings.get("content"),
        focus_x=float(settings.get("focus_x", 0.5)),
        focus_y=float(settings.get("focus_y", 0.5)),
        facecam=settings.get("facecam"),
        facecam_ratio=float(settings.get("facecam_ratio", 0.4)),
        facecam_top=bool(settings.get("facecam_top", True)),
    )
