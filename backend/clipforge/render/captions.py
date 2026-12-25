"""Untertitel: Wort-Zeitstempel → Wortgruppen → ASS (libass) mit Stil-Presets, Anpassungen und Animationen, plus SRT.

Ein Stil ist ein Preset (Schrift, Farben, Kontur, Effekte). Jede Option lässt sich pro Export überschreiben
(Schrift, Text-/Hervorhebungsfarbe, Größe, Position, Großschreibung, Wörter pro Zeile, Kontur) – siehe customize().
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

from ..core.paths import fonts_dir
from . import fontmetrics

# Farben im ASS-Format &HAABBGGRR (AA: 00 = deckend)
WHITE = "&H00FFFFFF"
BLACK = "&H00000000"


@dataclass(frozen=True)
class Font:
    id: str
    ass: str  # Name, unter dem libass die Schrift findet (Family + Stil bzw. Vollname)
    label: str
    width: float  # mittlere Zeichenbreite relativ zur Schriftgröße (für die Glas-Pille)


FONTS: dict[str, Font] = {f.id: f for f in (
    Font("inter-semibold", "Inter Display SemiBold", "Inter SemiBold", 0.41),
    Font("inter-bold", "Inter Display Bold", "Inter Bold", 0.44),
    Font("inter-black", "Inter Display Black", "Inter Black", 0.48),
    Font("poppins", "Poppins ExtraBold", "Poppins ExtraBold", 0.52),
    Font("anton", "Anton", "Anton (Impact-Stil)", 0.36),
    Font("bebas", "Bebas Neue", "Bebas Neue", 0.33),
    Font("bangers", "Bangers", "Bangers (Comic)", 0.42),
    Font("marker", "Permanent Marker", "Permanent Marker", 0.5),
    Font("serif", "DM Serif Display", "DM Serif Display", 0.43),
)}


@dataclass(frozen=True)
class CaptionStyle:
    id: str
    label: str
    font: str  # Font-ID
    size_ratio: float  # Schriftgröße relativ zur Ausgabebreite
    bold: bool
    uppercase: bool
    max_words: int
    max_chars: int
    primary: str
    highlight: str
    outline_color: str
    outline: float
    shadow: float
    back: str
    margin_v_ratio: float  # Abstand vom unteren Rand relativ zur Höhe
    animation: str  # Standard-Animation des Presets
    glass: bool = False  # Glas-Pille hinter dem Text (im ffmpeg-Filtergraph)
    glow: str | None = None  # Neon: Farbe des weichen Leuchtens
    box: str | None = None  # Farbbox hinter dem aktiven Wort
    spacing: float = 0.0
    tilt: float = 0.0  # leichte Drehung (Grad), z. B. für Marker
    description: str = ""

    @property
    def font_name(self) -> str:
        return FONTS[self.font].ass if self.font in FONTS else self.font


DEFAULT_STYLE = "beast"  # Impact mit Bounce; gleicher Wert in frontend/src/features/editor/store.ts

STYLES: dict[str, CaptionStyle] = {s.id: s for s in (
    CaptionStyle("beast", "Impact", "anton", 0.088, False, True, 2, 16, WHITE, "&H0000E6FF", BLACK, 6.5, 3.0,
                 "&H90000000", 0.30, "bounce", description="Große Großbuchstaben, dicke Kontur, Gelb-Akzent"),
    CaptionStyle("glass", "Apple Glass", "inter-semibold", 0.056, False, False, 6, 34, WHITE, WHITE, "&H40000000", 0,
                 1.2, BLACK, 0.16, "reveal", glass=True, description="Text auf echter Glas-Pille"),
    CaptionStyle("bold", "Bold Pop", "inter-black", 0.078, True, True, 3, 18, WHITE, "&H0034E1FF", BLACK, 5.0, 2.0,
                 "&H90000000", 0.28, "reveal", description="Kräftig, aktives Wort ploppt farbig"),
    CaptionStyle("karaoke", "Karaoke", "inter-bold", 0.058, True, False, 5, 30, WHITE, "&H0000D7FF", BLACK, 3.2,
                 1.5, "&H80000000", 0.20, "highlight", description="Ganze Zeile, gesprochenes Wort färbt sich"),
    CaptionStyle("box", "Highlight-Box", "inter-bold", 0.062, True, False, 4, 26, WHITE, WHITE, BLACK, 2.0, 0.0,
                 BLACK, 0.22, "highlight", box="&H00F25A8B", description="Farbige Box hinter dem aktiven Wort"),
    CaptionStyle("neon", "Neon", "poppins", 0.074, False, True, 3, 22, WHITE, "&H00FFF04D", "&H00FF3DE8", 2.2, 0.0,
                 BLACK, 0.26, "reveal", glow="&H00FF3DE8", description="Leuchtender Text mit farbigem Glow"),
    CaptionStyle("comic", "Comic", "bangers", 0.080, False, True, 3, 20, "&H0000F0FF", "&H004A4AFF", BLACK, 5.5, 3.5,
                 BLACK, 0.27, "bounce", spacing=1.5, description="Gelbe Comic-Schrift, springt ins Bild"),
    CaptionStyle("marker", "Marker", "marker", 0.064, False, False, 4, 24, WHITE, "&H0066FF99", BLACK, 3.0, 2.5,
                 "&H80000000", 0.24, "pop", tilt=-3.0, description="Handschrift, leicht schräg"),
    CaptionStyle("cinema", "Cinematic", "bebas", 0.070, False, True, 6, 34, WHITE, WHITE, BLACK, 0.0, 2.0,
                 "&H70000000", 0.12, "fade", spacing=3.0, description="Schmale Großbuchstaben, Kino-Look"),
    CaptionStyle("elegant", "Elegant", "serif", 0.060, False, False, 6, 36, WHITE, "&H00B4E1FF", BLACK, 0.0, 1.6,
                 "&H80000000", 0.16, "slide", description="Serifenschrift, gleitet sanft ein"),
    CaptionStyle("typewriter", "Typewriter", "inter-semibold", 0.054, False, False, 6, 34, WHITE, WHITE, BLACK, 2.0,
                 1.0, "&H80000000", 0.18, "typewriter", description="Buchstaben tippen sich ein"),
    CaptionStyle("clean", "Clean", "inter-semibold", 0.046, False, False, 8, 42, WHITE, WHITE, BLACK, 1.6, 1.0,
                 "&H80000000", 0.08, "group", description="Dezent, ganze Zeilen"),
    CaptionStyle("minimal", "Minimal", "inter-semibold", 0.040, False, False, 7, 40, WHITE, WHITE, BLACK, 0.0, 1.2,
                 "&H60000000", 0.10, "fade", description="Klein, ohne Kontur, weicher Schatten"),
)}

# Animationen: reveal = Wörter erscheinen beim Sprechen und federn ein; pop = alle sichtbar, aktives Wort federt;
# bounce = starkes Überschwingen; highlight = aktives Wort nur farbig; fade = Wörter blenden nacheinander ein;
# typewriter = Buchstaben tippen sich ein; slide = Zeile gleitet von unten ein; group = ganze Zeile blendet ein
ANIMATIONS = ("reveal", "pop", "bounce", "highlight", "fade", "typewriter", "slide", "group")
SPRING = r"\fscx78\fscy78\t(0,120,0.55,\fscx108\fscy108)\t(120,230,1.6,\fscx100\fscy100)"
BOUNCE = (r"\fscx40\fscy40\t(0,110,0.6,\fscx125\fscy125)\t(110,190,\fscx92\fscy92)"
          r"\t(190,260,\fscx100\fscy100)")
FADE_IN = r"\alpha&HFF&\t(0,70,\alpha&H00&)"
HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")


def hex_to_ass(value: str) -> str | None:
    """#RRGGBB → &H00BBGGRR (None bei ungültiger Eingabe)."""
    m = HEX_RE.match(value.strip()) if isinstance(value, str) else None
    if not m:
        return None
    rgb = m.group(1)
    return f"&H00{rgb[4:6]}{rgb[2:4]}{rgb[0:2]}".upper()


def ass_to_hex(color: str) -> str:
    c = color[-6:]
    return f"#{c[4:6]}{c[2:4]}{c[0:2]}".upper()


def customize(style: CaptionStyle, opts: dict | None) -> CaptionStyle:
    """Preset mit Nutzer-Anpassungen überschreiben (ungültige Werte werden ignoriert)."""
    if not opts:
        return style
    ch: dict = {}
    if opts.get("font") in FONTS:
        ch["font"] = opts["font"]
    for key, field in (("color", "primary"), ("highlight", "highlight"), ("outline_color", "outline_color")):
        if opts.get(key) and (c := hex_to_ass(opts[key])):
            ch[field] = c
    if opts.get("box_color") and style.box and (c := hex_to_ass(opts["box_color"])):
        ch["box"] = c
    if opts.get("glow_color") and style.glow and (c := hex_to_ass(opts["glow_color"])):
        ch["glow"] = c
    if isinstance(opts.get("size"), int | float):
        ch["size_ratio"] = style.size_ratio * min(1.8, max(0.5, float(opts["size"])))
    if isinstance(opts.get("outline"), int | float):
        ch["outline"] = style.outline * min(2.5, max(0.0, float(opts["outline"])))
    if isinstance(opts.get("position"), int | float):  # 0 = oben, 1 = unten (Unterkante des Texts)
        ch["margin_v_ratio"] = min(0.9, max(0.04, 1.0 - float(opts["position"])))
    if isinstance(opts.get("uppercase"), bool):
        ch["uppercase"] = opts["uppercase"]
    if isinstance(opts.get("max_words"), int) and 1 <= opts["max_words"] <= 10:
        ch["max_words"] = opts["max_words"]
        ch["max_chars"] = max(style.max_chars, opts["max_words"] * 7) if opts["max_words"] > style.max_words \
            else style.max_chars
    return replace(style, **ch)


def resolve_style(settings: dict) -> CaptionStyle | None:
    """Stil aus Export-Einstellungen: Preset + caption_opts (None = keine Untertitel)."""
    cap_id = settings.get("captions")
    if not cap_id or cap_id == "none" or cap_id not in STYLES:
        return None
    return customize(STYLES[cap_id], settings.get("caption_opts"))


def style_info(style: CaptionStyle) -> dict:
    """Für die Oberfläche: Preset mit Standardwerten der Anpassungen."""
    return {"id": style.id, "label": style.label, "description": style.description, "font": style.font,
            "color": ass_to_hex(style.primary), "highlight": ass_to_hex(style.highlight),
            "outline_color": ass_to_hex(style.outline_color), "box_color": ass_to_hex(style.box) if style.box else None,
            "glow_color": ass_to_hex(style.glow) if style.glow else None, "uppercase": style.uppercase,
            "max_words": style.max_words, "position": round(1 - style.margin_v_ratio, 3), "animation": style.animation,
            "glass": style.glass, "outline": style.outline, "tilt": style.tilt}


def group_words(segments: list[dict], start: float, end: float, style: CaptionStyle) -> list[dict]:
    """Bildet Wortgruppen im Bereich [start, end]; Zeiten relativ zum Clipstart."""
    words = []
    for seg in segments:
        if seg["end"] < start or seg["start"] > end:
            continue
        seg_words = seg.get("words") or [{"start": seg["start"], "end": seg["end"], "word": seg["text"]}]
        for w in seg_words:
            if w["end"] <= start or w["start"] >= end:
                continue
            text = w["word"].strip()
            if text:
                words.append({"start": max(0.0, w["start"] - start), "end": min(end, w["end"]) - start, "word": text})
    groups: list[dict] = []
    cur: list[dict] = []
    for w in words:
        if cur:
            gap = w["start"] - cur[-1]["end"]
            chars = sum(len(x["word"]) + 1 for x in cur) + len(w["word"])
            if len(cur) >= style.max_words or chars > style.max_chars or gap > 0.6 \
                    or cur[-1]["word"][-1:] in ".!?":
                groups.append({"start": cur[0]["start"], "end": cur[-1]["end"], "words": cur})
                cur = []
        cur.append(w)
    if cur:
        groups.append({"start": cur[0]["start"], "end": cur[-1]["end"], "words": cur})
    # Lücken zwischen Gruppen leicht überbrücken, damit Untertitel nicht flackern
    for a, b in zip(groups, groups[1:], strict=False):
        if 0 < b["start"] - a["end"] < 0.35:
            a["end"] = b["start"]
    return groups


def _ts(t: float) -> str:
    t = max(0.0, t)
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")").replace("\n", " ")


def _bgr(color: str) -> str:
    """&HAABBGGRR → &HBBGGRR& für Inline-Tags."""
    return "&H" + color[-6:] + "&"


def _typed(word: str, dur_ms: int) -> str:
    """Buchstaben nacheinander einblenden (Schreibmaschine) innerhalb der Sprechdauer des Wortes."""
    n = max(1, len(word))
    step = max(18, min(70, dur_ms // n))
    return "".join(rf"{{\alpha&HFF&\t({i * step},{i * step + 1},\alpha&H00&)}}{ch}" for i, ch in enumerate(word)) \
        + r"{\alpha&H00&}"


def build_ass(groups: list[dict], style: CaptionStyle, width: int, height: int, glass_mode: str = "dark",
              box: dict | None = None, animation: str | None = None) -> str:
    animation = animation if animation in ANIMATIONS else style.animation
    if style.glass and glass_mode == "light":
        style = replace(style, primary="&H00141414", highlight="&H00141414", shadow=0)
    size = round(width * style.size_ratio)
    margin_v = round(height * style.margin_v_ratio)
    margin_h = round(width * 0.08)
    bold = -1 if style.bold else 0
    styles = [("Cap", style.primary, style.outline_color, style.back, 1, style.outline, style.shadow)]
    if style.box:  # Box-Ebene: BorderStyle 3 zeichnet eine deckende Fläche in Konturfarbe
        styles.append(("Box", style.primary, style.box, style.box, 3, max(6.0, size * 0.16), 0))
    style_lines = "\n".join(
        f"Style: {name},{style.font_name},{size},{prim},{style.highlight},{outl},{back},{bold},0,0,0,100,100,"
        f"{style.spacing},{style.tilt},{bs},{ol},{sh},2,{margin_h},{margin_h},{margin_v},1"
        for name, prim, outl, back, bs, ol, sh in styles)
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, \
Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, \
MarginV, Encoding
{style_lines}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    if box:
        cx, cy, an = box["x"] + box["w"] // 2, box["y"] + box["h"] // 2, 5
    else:
        cx, cy, an = width // 2, height - margin_v, 2
    pos = rf"\an{an}\pos({cx},{cy})"
    glow = (rf"\bord{max(6, round(size * 0.2))}\blur{max(8, round(size * 0.3))}\1a&HFF&\4a&HFF&\3a&H30&"
            rf"\3c{_bgr(style.glow)}") if style.glow else ""
    lines: list[str] = []

    def emit(start: float, end: float, body: str, lead: str = "", box_body: str | None = None) -> None:
        if end <= start:
            return
        a, b = _ts(start), _ts(end)
        if glow:
            lines.append(f"Dialogue: 0,{a},{b},Cap,,0,0,0,,{{{pos}{lead}{glow}}}{body}")
        if box_body is not None:
            lines.append(f"Dialogue: 1,{a},{b},Box,,0,0,0,,{{{pos}{lead}}}{box_body}")
        lines.append(f"Dialogue: 2,{a},{b},Cap,,0,0,0,,{{{pos}{lead}}}{body}")

    for g in groups:
        words = [_esc(w["word"].upper() if style.uppercase else w["word"]) for w in g["words"]]
        if animation in ("group", "slide"):
            lead = r"\fad(120,90)\fscx96\fscy96\t(0,180,0.6,\fscx100\fscy100)"
            if animation == "slide":
                lead = rf"\fad(160,90)\move({cx},{cy + round(size * 0.9)},{cx},{cy},0,260)"
            emit(g["start"], g["end"], " ".join(words), lead)
            continue
        for i, w in enumerate(g["words"]):
            s = w["start"] if i else g["start"]
            e = g["words"][i + 1]["start"] if i + 1 < len(g["words"]) else g["end"]
            dur_ms = int(max(0.05, min(w["end"], e) - w["start"]) * 1000)
            parts, box_parts = [], []
            for j, word in enumerate(words):
                if j < i:
                    parts.append(word)
                    box_parts.append(rf"{{\alpha&HFF&}}{word}")
                    continue
                if j > i:
                    # reveal/fade/bounce/typewriter: Zeile wächst zentriert Wort für Wort; pop/highlight: ganze Zeile
                    if animation in ("pop", "highlight"):
                        parts.append(word)
                        box_parts.append(rf"{{\alpha&HFF&}}{word}")
                    continue
                color = rf"\c{_bgr(style.highlight)}"
                if animation == "typewriter":
                    parts.append(rf"{{{color}}}" + _typed(word, dur_ms) + rf"{{\c{_bgr(style.primary)}}}")
                else:
                    fx = {"reveal": FADE_IN + SPRING, "pop": SPRING, "bounce": FADE_IN + BOUNCE,
                          "fade": r"\alpha&HFF&\t(0,160,\alpha&H00&)", "highlight": ""}[animation]
                    parts.append(rf"{{{color}{fx}}}{word}{{\c{_bgr(style.primary)}\alpha&H00&\fscx100\fscy100}}")
                box_parts.append(rf"{{\alpha&H00&\1a&HFF&}}{word}{{\alpha&HFF&}}")
            lead = r"\fad(80,0)" if i == 0 else ""
            emit(s, e, " ".join(parts), lead, " ".join(box_parts) if style.box else None)
    return header + "\n".join(lines) + "\n"


def build_srt(groups: list[dict]) -> str:
    def ts(t: float) -> str:
        ms = int(round(t * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    out = []
    for i, g in enumerate(groups, 1):
        out.append(f"{i}\n{ts(g['start'])} --> {ts(g['end'])}\n{' '.join(w['word'] for w in g['words'])}\n")
    return "\n".join(out)


def build_headline(text: str, width: int, height: int, picture_top: float | None) -> str:
    """Feste Überschrift über die ganze Länge: schwarze Schrift auf weißer, runder Fläche, klar anders als Untertitel.

    picture_top: Oberkante des ganzen Bilds (Blur, Fit); die Überschrift steht direkt darüber. Sonst oben im Bild,
    unterhalb der Leiste von TikTok.
    """
    m = fontmetrics.load(fonts_dir() / "Anton-Regular.ttf")
    words = _esc(text).upper().split()
    size, room = width * 0.115, width * 0.78
    lines = [" ".join(words)]
    if m.width(lines[0]) * size > room and len(words) > 1:  # zwei möglichst gleich lange Zeilen
        cut = min(range(1, len(words)), key=lambda i: max(m.width(" ".join(words[:i])), m.width(" ".join(words[i:]))))
        lines = [" ".join(words[:cut]), " ".join(words[cut:])]
    longest = max(m.width(x) for x in lines)
    size = min(size, room / longest)
    cap, step = m.cap * size, m.cap * size * 1.35
    pad_x, pad_y = size * 0.34, size * 0.27
    bw, bh = longest * size + 2 * pad_x, cap + step * (len(lines) - 1) + 2 * pad_y
    if picture_top is not None and picture_top > bh * 1.3:
        top = picture_top - bh - size * 0.4
    else:
        top = height * (0.115 if height > width else 0.05)
    x, r = (width - bw) / 2, min(size * 0.24, bh / 2)
    k = r * 0.45  # Kontrollpunkte für Viertelkreise
    a, b, c, d = 0.0, 0.0, bw, bh
    shape = (f"m {a + r:.0f} {b:.0f} l {c - r:.0f} {b:.0f} b {c - k:.0f} {b:.0f} {c:.0f} {b + k:.0f} {c:.0f} {b + r:.0f} "
             f"l {c:.0f} {d - r:.0f} b {c:.0f} {d - k:.0f} {c - k:.0f} {d:.0f} {c - r:.0f} {d:.0f} "
             f"l {a + r:.0f} {d:.0f} b {a + k:.0f} {d:.0f} {a:.0f} {d - k:.0f} {a:.0f} {d - r:.0f} "
             f"l {a:.0f} {b + r:.0f} b {a:.0f} {b + k:.0f} {a + k:.0f} {b:.0f} {a + r:.0f} {b:.0f}")
    out = [f"Dialogue: 0,0:00:00.00,9:59:59.00,Head,,0,0,0,,{{\\an7\\pos({x:.0f},{top:.0f})\\c&HFFFFFF&\\p1}}{shape}"]
    for n, line in enumerate(lines):
        baseline = top + pad_y + cap + step * n
        out.append(f"Dialogue: 1,0:00:00.00,9:59:59.00,Head,,0,0,0,,"
                   f"{{\\an2\\pos({width // 2},{baseline + m.descent * size:.0f})}}{line}")
    events = "\n".join(out)
    return f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, \
Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, \
MarginV, Encoding
Style: Head,{FONTS["anton"].ass},{size:.1f},&H00101010,&H00101010,{BLACK},{BLACK},0,0,0,0,100,100,0,0,1,0,0,2,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
{events}
"""


def text_lines(groups: list[dict], style: CaptionStyle, width: int) -> int:
    """Geschätzte Zeilenzahl der längsten Gruppe (1 oder 2)."""
    longest = max((sum(len(w["word"]) + 1 for w in g["words"]) for g in groups), default=0)
    cw = FONTS[style.font].width if style.font in FONTS else 0.41
    return 2 if longest * width * style.size_ratio * cw * (1.15 if style.uppercase else 1.0) > width * 0.84 else 1


def below_picture(style: CaptionStyle, groups: list[dict], width: int, height: int, src_ratio: float) -> CaptionStyle:
    """Untertitel in die freie Fläche unter dem ganzen Bild setzen (Blur und Fit), damit sie nichts verdecken.
    Ist dort kein Platz, bleibt die Position des Stils."""
    size = width * style.size_ratio
    picture_bottom = (height + min(height, width / src_ratio)) / 2
    bottom = picture_bottom + size * ((0.65 if style.glass or style.box else 0.4) + 1.22 * text_lines(groups, style, width))
    if bottom > height * 0.86:  # darunter liegen in TikTok Name und Beschreibung
        return style
    return replace(style, margin_v_ratio=1 - bottom / height)


def glass_box(groups: list[dict], style: CaptionStyle, width: int, height: int) -> dict | None:
    """Geometrie der Glas-Pille: feste Größe für alle Gruppen (ruhiges Bild), sichtbar nur während Text läuft."""
    if not style.glass or not groups:
        return None
    size = width * style.size_ratio
    longest = max(sum(len(w["word"]) + 1 for w in g["words"]) for g in groups)
    max_text = width * 0.84  # entspricht MarginL/R des ASS-Stils
    cw = FONTS[style.font].width if style.font in FONTS else 0.41
    text_w = longest * size * cw * (1.15 if style.uppercase else 1.0)
    lines = 2 if text_w > max_text else 1
    line_h = size * 1.22
    pad_v, pad_h = size * 0.5, size * 0.85
    box_w = int(min(width * 0.92, min(text_w, max_text) + 2 * pad_h)) // 2 * 2
    box_h = int(lines * line_h + 2 * pad_v) // 2 * 2
    text_bottom = height - height * style.margin_v_ratio
    y = int(text_bottom + size * 0.18 + pad_v - box_h) // 2 * 2
    x = (width - box_w) // 2 // 2 * 2
    windows = [(round(g["start"], 3), round(g["end"], 3)) for g in groups]
    return {"x": x, "y": y, "w": box_w, "h": box_h, "radius": int(box_h / 2 if lines == 1 else size * 0.75),
            "windows": windows}
