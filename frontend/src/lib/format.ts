export function fmtTime(t: number, withMs = false): string {
  if (!Number.isFinite(t)) return "0:00";
  const neg = t < 0;
  t = Math.abs(t);
  const h = Math.floor(t / 3600);
  const m = Math.floor((t % 3600) / 60);
  const s = Math.floor(t % 60);
  const ms = Math.floor((t % 1) * 10);
  const core = h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
  return (neg ? "-" : "") + core + (withMs ? `.${ms}` : "");
}

export function parseTime(v: string): number | null {
  const parts = v.trim().split(":").map(Number);
  if (!parts.length || parts.some((p) => Number.isNaN(p))) return null;
  return parts.reduce((acc, p) => acc * 60 + p, 0);
}

export function fmtBytes(b: number): string {
  if (b < 1024 * 1024) return `${(b / 1024).toFixed(0)} KB`;
  if (b < 1024 ** 3) return `${(b / 1024 ** 2).toFixed(1)} MB`;
  return `${(b / 1024 ** 3).toFixed(2)} GB`;
}

export function fmtRelative(iso: string): string {
  const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : iso + "Z");
  const diff = (Date.now() - d.getTime()) / 1000;
  if (diff < 60) return "gerade eben";
  if (diff < 3600) return `vor ${Math.floor(diff / 60)} Min.`;
  if (diff < 86400) return `vor ${Math.floor(diff / 3600)} Std.`;
  return d.toLocaleDateString("de-DE", { day: "2-digit", month: "short" });
}

export function detectPlatform(url: string): "youtube" | "twitch" | "local" | null {
  const u = url.trim().toLowerCase();
  if (!u) return null;
  if (/youtu\.?be/.test(u)) return "youtube";
  if (/twitch\.tv/.test(u)) return "twitch";
  if (/^([a-z]:[\\/]|\/|file:)/.test(u)) return "local";
  return null;
}

/** Zahlen vollständig mit Tausenderpunkt, ab einer Million kurz (1,2 Mio.). */
export function fmtCount(n: number): string {
  return n.toLocaleString("de-DE", Math.abs(n) < 1_000_000 ? { maximumFractionDigits: 0 } : { notation: "compact", maximumFractionDigits: 1 });
}

/** Datum (YYYY-MM-DD als lokaler Tag, sonst Zeitstempel). */
export function fmtDay(iso: string, year = false): string {
  const d = new Date(iso.length === 10 ? `${iso}T00:00` : iso);
  return d.toLocaleDateString("de-DE", { day: "numeric", month: "short", ...(year ? { year: "numeric" } : {}) });
}

/** Rundet das Achsenende auf eine glatte, durch zwei teilbare Zahl auf. */
export function niceMax(v: number): number {
  if (v <= 10) return Math.max(2, 2 * Math.ceil(v / 2));
  const p = 10 ** Math.floor(Math.log10(v));
  return [1, 1.2, 1.6, 2, 3, 4, 5, 6, 8, 10].map((m) => Math.round(m * p)).find((m) => m >= v)!;
}
