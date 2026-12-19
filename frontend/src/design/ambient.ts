/**
 * Leitet die Umgebungsfarben (--ambient-1..3) aus einem Bild/Video-Frame ab.
 * Xiaomi-Glass nutzt sie für Farbakzente, Apple-Glass für den dynamischen Hintergrund.
 */
const DEFAULT = ["88 120 255", "168 92 255", "40 200 220"];

export function setAmbient(colors: string[] | null) {
  const root = document.documentElement;
  (colors ?? DEFAULT).forEach((c, i) => root.style.setProperty(`--ambient-${i + 1}`, c));
}

export function ambientFromElement(el: HTMLVideoElement | HTMLImageElement): string[] | null {
  try {
    const c = document.createElement("canvas");
    c.width = 24;
    c.height = 14;
    const ctx = c.getContext("2d", { willReadFrequently: true });
    if (!ctx) return null;
    ctx.drawImage(el, 0, 0, c.width, c.height);
    const d = ctx.getImageData(0, 0, c.width, c.height).data;
    const zones = [
      [0, 0, 8, 14],
      [16, 0, 24, 14],
      [8, 4, 16, 14],
    ];
    return zones.map(([x0, y0, x1, y1]) => {
      let r = 0, g = 0, b = 0, n = 0;
      for (let y = y0; y < y1; y++)
        for (let x = x0; x < x1; x++) {
          const i = (y * c.width + x) * 4;
          r += d[i]; g += d[i + 1]; b += d[i + 2]; n++;
        }
      return boost(r / n, g / n, b / n);
    });
  } catch {
    return null; // z. B. CORS-geschützte Thumbnails
  }
}

/** Sättigung und Helligkeit anheben, damit auch graue Frames einen sichtbaren Akzent ergeben. */
function boost(r: number, g: number, b: number): string {
  const max = Math.max(r, g, b), min = Math.min(r, g, b);
  const l = (max + min) / 2;
  const s = max === min ? 0 : (max - min) / (255 - Math.abs(max + min - 255));
  const factor = s < 0.25 ? 1.8 : 1.3;
  const mix = (v: number) => Math.max(0, Math.min(255, l + (v - l) * factor + (150 - l) * 0.35));
  return `${Math.round(mix(r))} ${Math.round(mix(g))} ${Math.round(mix(b))}`;
}
