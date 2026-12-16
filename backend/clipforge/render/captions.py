"""Untertitel: Wort-Zeitstempel → Wortgruppen → ASS (libass) mit Stil-Presets und Animationen, plus SRT."""
from __future__ import annotations

from dataclasses import dataclass

# Farben im ASS-Format &HAABBGGRR (AA: 00 = deckend)
WHITE = "&H00FFFFFF"


@dataclass(frozen=True)
class CaptionStyle:
    id: str
    label: str
    font: str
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
    border_style: int  # 1 = Kontur + Schatten, 3 = Box
    margin_v_ratio: float  # Abstand vom unteren Rand relativ zur Höhe
    pop: bool  # aktives Wort kurz aufploppen lassen
    glass: bool  # Glas-Pille hinter dem Text (wird im ffmpeg-Filtergraph gerendert)


STYLES: dict[str, CaptionStyle] = {
    "glass": CaptionStyle("glass", "Apple Glass", "Inter Display SemiBold", 0.056, False, False, 6, 34,
                          WHITE, "&H00FFFFFF", "&H40000000", 0, 1.2, "&H00000000", 1, 0.16, False, True),
    "karaoke": CaptionStyle("karaoke", "Karaoke", "Inter Display Bold", 0.058, True, False, 5, 30,
                            WHITE, "&H0000D7FF", "&H00000000", 3.2, 1.5, "&H80000000", 1, 0.2, True, False),
    "bold": CaptionStyle("bold", "Bold Pop", "Inter Display Black", 0.078, True, True, 3, 18,
                         WHITE, "&H0034E1FF", "&H00000000", 5.0, 2.0, "&H90000000", 1, 0.28, True, False),
    "clean": CaptionStyle("clean", "Clean", "Inter Display SemiBold", 0.046, False, False, 8, 42,
                          WHITE, WHITE, "&H00000000", 1.6, 1.0, "&H80000000", 1, 0.08, False, False),
}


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


# Wort-Einsprung: aus 78 % auf 108 % (schnell), dann auf 100 % zurückfedern; Alpha blendet parallel ein
SPRING = r"\alpha&HFF&\fscx78\fscy78\t(0,70,\alpha&H00&)\t(0,120,0.55,\fscx108\fscy108)\t(120,230,1.6,\fscx100\fscy100)"
ANIMATIONS = ("reveal", "highlight", "group")


def build_ass(groups: list[dict], style: CaptionStyle, width: int, height: int, glass_mode: str = "dark",
              box: dict | None = None, animation: str = "reveal") -> str:
    """animation: reveal = Wörter erscheinen nacheinander und federn ein; highlight = Gruppe sichtbar, aktives Wort
    hervorgehoben + Spring; group = ganze Gruppe blendet weich ein."""
    if animation not in ANIMATIONS:
        animation = "reveal"
    if style.glass and glass_mode == "light":
        from dataclasses import replace

        style = replace(style, primary="&H00141414", highlight="&H00141414", shadow=0)
    size = round(width * style.size_ratio)
    margin_v = round(height * style.margin_v_ratio)
    bold = -1 if style.bold else 0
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
Style: Cap,{style.font},{size},{style.primary},{style.highlight},{style.outline_color},{style.back},{bold},0,0,0,\
100,100,0,0,{style.border_style},{style.outline},{style.shadow},2,{round(width * 0.08)},{round(width * 0.08)},\
{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    pos = rf"\an5\pos({box['x'] + box['w'] // 2},{box['y'] + box['h'] // 2})" if box else ""
    for g in groups:
        words = [_esc(w["word"].upper() if style.uppercase else w["word"]) for w in g["words"]]
        if animation == "group":
            # Ganze Gruppe, sanftes Ein-/Ausblenden + minimales Aufziehen (Apple-artige Bewegung)
            anim = rf"{{{pos}\fad(120,90)\fscx96\fscy96\t(0,180,0.6,\fscx100\fscy100)}}"
            lines.append(f"Dialogue: 0,{_ts(g['start'])},{_ts(g['end'])},Cap,,0,0,0,,{anim}{' '.join(words)}")
            continue
        # Pro Wort ein Event: aktives Wort federt ein (Spring mit leichtem Überschwingen)
        hi = style.highlight if style.highlight != style.primary or animation == "reveal" else style.primary
        for i, w in enumerate(g["words"]):
            s = w["start"] if i else g["start"]
            e = g["words"][i + 1]["start"] if i + 1 < len(g["words"]) else g["end"]
            if e <= s:
                continue
            parts = []
            for j, word in enumerate(words):
                if j < i:
                    parts.append(word)
                elif j == i:
                    parts.append(rf"{{\c{_bgr(hi)}{SPRING}}}{word}{{\c{_bgr(style.primary)}\alpha&H00&\fscx100\fscy100}}")
                elif animation == "reveal":
                    parts.append(rf"{{\alpha&HFF&}}{word}{{\alpha&H00&}}")  # Platz bleibt reserviert: kein Springen
                else:
                    parts.append(word)
            fade = r"\fad(80,0)" if i == 0 else ""
            lines.append(f"Dialogue: 0,{_ts(s)},{_ts(e)},Cap,,0,0,0,,{{{pos}{fade}}}{' '.join(parts)}")
    return header + "\n".join(lines) + "\n"


def _bgr(color: str) -> str:
    """&HAABBGGRR → &HBBGGRR& für Inline-Tags."""
    return "&H" + color[-6:] + "&"


def build_srt(groups: list[dict]) -> str:
    def ts(t: float) -> str:
        ms = int(round(t * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    out = []
    for i, g in enumerate(groups, 1):
        out.append(f"{i}\n{ts(g['start'])} --> {ts(g['end'])}\n{' '.join(w['word'] for w in g['words'])}\n")
    return "\n".join(out)


def glass_box(groups: list[dict], style: CaptionStyle, width: int, height: int) -> dict | None:
    """Geometrie der Glas-Pille: feste Größe für alle Gruppen (ruhiges Bild), sichtbar nur während Text läuft."""
    if not style.glass or not groups:
        return None
    size = width * style.size_ratio
    longest = max(sum(len(w["word"]) + 1 for w in g["words"]) for g in groups)
    max_text = width * 0.84  # entspricht MarginL/R des ASS-Stils
    text_w = longest * size * 0.41  # mittlere Zeichenbreite Inter Display SemiBold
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
