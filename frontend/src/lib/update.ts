import { useEffect } from "react";
import { useLocation } from "react-router";
import { useJobs } from "./live";

const entry = (doc: Document) => doc.querySelector('script[type="module"][src]')?.getAttribute("src");

/**
 * Lädt die Oberfläche neu, wenn ClipForge aktualisiert wurde. Im Dashboard bleibt sie sonst beliebig lange auf dem
 * alten Stand. Im Editor nie, dort könnte ein ungespeicherter Schnitt offen sein; dann beim Verlassen.
 */
export function useReloadAfterUpdate() {
  const connected = useJobs((s) => s.connected);
  const { pathname } = useLocation();
  useEffect(() => {
    if (!connected || import.meta.env.DEV || import.meta.env.VITE_DEMO === "1" || pathname.startsWith("/p/")) return;
    const stop = new AbortController();
    fetch("/", { cache: "no-store", signal: stop.signal })
      .then((r) => (r.ok ? r.text() : ""))
      .then((html) => {
        const now = entry(new DOMParser().parseFromString(html, "text/html"));
        if (now && now !== entry(document) && !stop.signal.aborted) location.reload();
      })
      .catch(() => { /* nicht erreichbar: beim nächsten Verbinden */ });
    return () => stop.abort();
  }, [connected, pathname]);
}
