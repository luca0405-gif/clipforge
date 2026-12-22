/** Kleine Helfer: sicheres HTML, Zahlen, Zeiten, Symbole. */
class Html { constructor(s) { this.s = s; } toString() { return this.s; } }
const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
const wert = (v) => (Array.isArray(v) ? v.map(wert).join("") : v instanceof Html ? v.s : v == null || v === false ? "" : String(v).replace(/[&<>"']/g, (c) => ESC[c]));

/** Vorlage, die jeden eingesetzten Wert maskiert. Nur Ergebnisse von html`…` bleiben HTML. */
export const html = (teile, ...werte) => new Html(teile.reduce((a, t, i) => a + wert(werte[i - 1]) + t));

/** Nur http(s)-Adressen in Links und Bildern zulassen. */
export const adresse = (u) => (/^https?:\/\//i.test(u ?? "") ? u : "");

export const zahl = (n) => (n == null ? "–" : Math.round(n).toLocaleString("de-DE"));
export const plus = (n) => (n == null ? "–" : `+${zahl(n)}`);
export const euro = (n) => n.toLocaleString("de-DE", { style: "currency", currency: "EUR" });
export const tag = (d, jahr) => new Date(d).toLocaleDateString("de-DE", { day: "numeric", month: "long", ...(jahr && { year: "numeric" }) });
export const tagKurz = (d) => new Date(d).toLocaleDateString("de-DE", { day: "numeric", month: "short" });
export const monat = (m, stil = "long") => new Date(`${m}-15T12:00`).toLocaleDateString("de-DE", { month: stil });
export const heute = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10); };

export function vor(d) {
  const min = Math.round((Date.now() - new Date(d)) / 6e4);
  if (min < 1) return "gerade eben";
  if (min < 60) return min === 1 ? "vor 1 Minute" : `vor ${min} Minuten`;
  const std = Math.round(min / 60);
  if (std < 24) return std === 1 ? "vor 1 Stunde" : `vor ${std} Stunden`;
  return `am ${tag(d)}`;
}

/** Veränderung in Prozent, null ohne Vergleichswert. */
export const prozent = (neu, alt) => (alt ? Math.round((100 * (neu - alt)) / alt) : null);
export const trend = (p, text) => (p == null ? "" : html`<span class="${p >= 0 ? "hoch" : "runter"}">${p >= 0 ? "+" : "−"}${Math.abs(p)} %</span> <span class="leise">${text}</span>`);

// Symbole: Lucide (ISC-Lizenz, https://lucide.dev)
const PFADE = {
  start: '<path d="M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8"/><path d="M3 10a2 2 0 0 1 .709-1.528l7-6a2 2 0 0 1 2.582 0l7 6A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  clipforge: '<path d="m12.296 3.464 3.02 3.956"/><path d="M20.2 6 3 11l-.9-2.4c-.3-1.1.3-2.2 1.3-2.5l13.5-4c1.1-.3 2.2.3 2.5 1.3z"/><path d="M3 11h18v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="m6.18 5.276 3.1 3.899"/>',
  tiktok: '<path d="M3 3v16a2 2 0 0 0 2 2h16"/><path d="M18 17V9"/><path d="M13 17V5"/><path d="M8 17v-3"/>',
  einnahmen: '<path d="M4 10h12"/><path d="M4 14h9"/><path d="M19 6a7.7 7.7 0 0 0-5.2-2A7.9 7.9 0 0 0 6 12c0 4.4 3.5 8 7.8 8 2 0 3.8-.8 5.2-2"/>',
  auftraege: '<path d="M13 5h8"/><path d="M13 12h8"/><path d="M13 19h8"/><path d="m3 17 2 2 4-4"/><path d="m3 7 2 2 4-4"/>',
  agenten: '<path d="M12 8V4H8"/><rect width="16" height="12" x="4" y="8" rx="2"/><path d="M2 14h2"/><path d="M20 14h2"/><path d="M15 13v2"/><path d="M9 13v2"/>',
  weitere: '<rect width="7" height="7" x="3" y="3" rx="1"/><rect width="7" height="7" x="14" y="3" rx="1"/><rect width="7" height="7" x="14" y="14" rx="1"/><rect width="7" height="7" x="3" y="14" rx="1"/>',
  pfeil: '<path d="m9 18 6-6-6-6"/>',
  zurueck: '<path d="m15 18-6-6 6-6"/>',
  neu: '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>',
  frage: '<path d="M2.992 16.342a2 2 0 0 1 .094 1.167l-1.065 3.29a1 1 0 0 0 1.236 1.168l3.413-.998a2 2 0 0 1 1.099.092 10 10 0 1 0-4.777-4.719"/>',
  arbeit: '<path d="M21 12a9 9 0 1 1-6.219-8.56"/>',
  pause: '<path d="M8 5v14"/><path d="M16 5v14"/>',
  fertig: '<path d="M20 6 9 17l-5-5"/>',
  fehler: '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
  extern: '<path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
};
export const symbol = (name) => new Html(`<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${PFADE[name]}</svg>`);
