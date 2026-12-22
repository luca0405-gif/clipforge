import { useEffect } from "react";
import { useLocation, useNavigate } from "react-router";
import { useAppearance } from "../design/appearance";
import { EMBEDDED, useHiddenNav } from "./embed";
import { useJobs } from "./live";

/**
 * Nachrichten zwischen ClipForge und dem Dashboard (Gegenstück: public/clipforge-panel.js).
 * Wer ClipForge einbetten darf, legt der Server per frame-ancestors fest; hier zählt nur das direkte Elternfenster.
 */
const post = (type: string, data: object = {}) => window.parent.postMessage({ type: `clipforge:${type}`, ...data }, "*");

export function useEmbedBridge() {
  const nav = useNavigate();
  const { pathname } = useLocation();
  const connected = useJobs((s) => s.connected);
  const running = useJobs((s) => Object.values(s.jobs).filter((j) => j.status === "running" || j.status === "queued").length);

  useEffect(() => {
    if (!EMBEDDED) return;
    const onMessage = (ev: MessageEvent) => {
      if (ev.source !== window.parent) return;
      const d = ev.data;
      if (d?.type === "clipforge:navigate" && typeof d.path === "string" && /^\/(?!\/)/.test(d.path)) nav(d.path);
      if (d?.type === "clipforge:appearance") {
        if (d.theme === "apple" || d.theme === "xiaomi") useAppearance.getState().setTheme(d.theme);
        if (d.mode === "light" || d.mode === "dark" || d.mode === "system") useAppearance.getState().setMode(d.mode);
        if (Array.isArray(d.hide)) useHiddenNav.setState({ hidden: d.hide });
      }
    };
    window.addEventListener("message", onMessage);
    post("ready");
    return () => window.removeEventListener("message", onMessage);
  }, [nav]);

  useEffect(() => { if (EMBEDDED) post("route", { path: pathname }); }, [pathname]);
  useEffect(() => { if (EMBEDDED) post("status", { connected, running }); }, [connected, running]);
}
