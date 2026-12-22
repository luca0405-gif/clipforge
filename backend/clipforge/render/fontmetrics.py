"""Zeichenbreiten direkt aus einer TrueType-Datei, um Flächen passend hinter Text zu zeichnen (ohne weitere Pakete)."""
from __future__ import annotations

import struct
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass(frozen=True)
class Metrics:
    """Maße relativ zur ASS-Schriftgröße (libass: Größe = winAscent + winDescent)."""
    widths: dict[int, float]
    cap: float
    descent: float

    def width(self, text: str) -> float:
        return sum(self.widths.get(ord(ch), 0.5) for ch in text)


@lru_cache(maxsize=8)
def load(path: Path) -> Metrics:
    d = path.read_bytes()
    n = struct.unpack_from(">H", d, 4)[0]
    tables = {d[12 + 16 * i: 16 + 16 * i].decode("latin-1"): struct.unpack_from(">I", d, 20 + 16 * i)[0] for i in range(n)}
    os2, hhea, hmtx, cmap = tables["OS/2"], tables["hhea"], tables["hmtx"], tables["cmap"]
    ascent, descent = struct.unpack_from(">HH", d, os2 + 74)
    cap = struct.unpack_from(">h", d, os2 + 88)[0]
    long_metrics = struct.unpack_from(">H", d, hhea + 34)[0]
    size = float(ascent + descent)

    def advance(glyph: int) -> float:
        return struct.unpack_from(">H", d, hmtx + 4 * min(glyph, long_metrics - 1))[0] / size

    widths: dict[int, float] = {}
    for i in range(struct.unpack_from(">H", d, cmap + 2)[0]):
        sub = cmap + struct.unpack_from(">I", d, cmap + 8 + 8 * i)[0]
        if struct.unpack_from(">H", d, sub)[0] != 4:  # Format 4 deckt alle üblichen Zeichen ab
            continue
        segs = struct.unpack_from(">H", d, sub + 6)[0] // 2
        ends, starts = sub + 14, sub + 16 + 2 * segs
        for k in range(segs):
            end, start = struct.unpack_from(">H", d, ends + 2 * k)[0], struct.unpack_from(">H", d, starts + 2 * k)[0]
            delta = struct.unpack_from(">H", d, starts + 2 * segs + 2 * k)[0]
            at = starts + 4 * segs + 2 * k
            offset = struct.unpack_from(">H", d, at)[0]
            for ch in range(start, min(end, 0xFFFE) + 1):
                glyph = ch if not offset else struct.unpack_from(">H", d, at + offset + 2 * (ch - start))[0]
                widths[ch] = advance((glyph + delta) & 0xFFFF) if glyph or not offset else 0.5
        break
    return Metrics(widths, cap / size, descent / size)
