/** Holt alle Daten: ClipForge direkt, den Rest über backend.py. Mit ?demo in der Adresse (oder data-demo an <html>) kommen Beispieldaten. */
import config from "./config.js";

export const DEMO = new URLSearchParams(location.search).has("demo") || "demo" in document.documentElement.dataset;
const beispiel = DEMO ? await import("./beispieldaten.js") : null;

async function hole(url, opt) {
  const r = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(opt?.warten ?? 15000), ...opt });
  const text = await r.text();
  let daten = null;
  try { daten = JSON.parse(text); } catch { /* keine JSON-Antwort, unten behandelt */ }
  if (!r.ok) throw new Error(daten?.detail?.message ?? (typeof daten?.detail === "string" ? daten.detail : daten?.message) ?? `Fehler ${r.status}`);
  if (daten === null) throw new Error("Unerwartete Antwort");
  return daten;
}
const clipforge = (pfad, opt) => hole(config.clipforge + pfad, opt);
const eigene = (pfad, opt) => hole(config.api + pfad, opt);

const echt = {
  clips: () => clipforge("/api/dashboard/summary?limit=50"),
  tiktok: (konto) => clipforge(`/api/tiktok/overview?days=14${konto ? `&account=${encodeURIComponent(konto)}` : ""}`),
  video: (id) => clipforge(`/api/tiktok/videos/${encodeURIComponent(id)}`),
  tiktokNeu: () => clipforge("/api/tiktok/sync", { method: "POST", warten: 180000 }),
  auftraege: () => eigene("/auftraege"),
  auftragAktion: (id, aktion) => eigene(`/auftraege/${encodeURIComponent(id)}/${aktion}`, { method: "POST" }),
  einnahmen: () => eigene("/einnahmen"),
  agenten: () => eigene("/agenten", { warten: 60000 }),
};
export const daten = beispiel?.daten ?? echt;
