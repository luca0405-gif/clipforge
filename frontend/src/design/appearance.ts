import { create } from "zustand";
import { persist } from "zustand/middleware";
import { EMBEDDED } from "../lib/embed";

export type Theme = "apple" | "xiaomi";
export type Mode = "light" | "dark" | "system";
export type Fx = "auto" | "full" | "lite" | "off";

type Appearance = {
  theme: Theme;
  mode: Mode;
  fx: Fx;
  /** automatisch ermittelte Stufe (bei fx = auto) */
  detectedFx: "full" | "lite" | "off";
  setTheme: (t: Theme) => void;
  setMode: (m: Mode) => void;
  setFx: (f: Fx) => void;
  setDetectedFx: (f: "full" | "lite" | "off") => void;
};

export const useAppearance = create<Appearance>()(
  persist(
    (set) => ({
      theme: "apple",
      mode: "system",
      fx: "auto",
      detectedFx: "full",
      setTheme: (theme) => set({ theme }),
      setMode: (mode) => set({ mode }),
      setFx: (fx) => set({ fx }),
      setDetectedFx: (detectedFx) => set({ detectedFx }),
    }),
    // Eigener Speicherplatz im Dashboard: Dessen Hell/Dunkel-Vorgabe ändert ClipForge im eigenen Tab nicht.
    { name: EMBEDDED ? "clipforge.appearance.embed" : "clipforge.appearance", partialize: (s) => ({ theme: s.theme, mode: s.mode, fx: s.fx }) },
  ),
);

export function resolvedMode(mode: Mode): "light" | "dark" {
  if (mode !== "system") return mode;
  return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
}

export function isChromium(): boolean {
  const brands = (navigator as Navigator & { userAgentData?: { brands: { brand: string }[] } }).userAgentData?.brands;
  if (brands) return brands.some((b) => /Chromium/i.test(b.brand));
  return /Chrome\//.test(navigator.userAgent);
}

/** Wendet die Darstellung auf <html> an – mit kurzer View-Transition, wenn verfügbar. */
export function applyAppearance(s: Pick<Appearance, "theme" | "mode" | "fx" | "detectedFx">, animate = true) {
  const root = document.documentElement;
  const fx = s.fx === "auto" ? s.detectedFx : s.fx;
  const next = { theme: s.theme, mode: resolvedMode(s.mode), fx, refract: isChromium() ? "on" : "off" };
  const same = root.dataset.theme === next.theme && root.dataset.mode === next.mode && root.dataset.fx === next.fx;
  if (same && root.dataset.refract === next.refract) return;
  const write = () => {
    root.dataset.theme = next.theme;
    root.dataset.mode = next.mode;
    root.dataset.fx = next.fx;
    root.dataset.refract = next.refract;
  };
  const doc = document as Document & { startViewTransition?: (cb: () => void) => unknown };
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (animate && !same && doc.startViewTransition && !reduced && fx !== "off") doc.startViewTransition(write);
  else write();
}

/**
 * Ermittelt eine passende Effektstufe:
 * - kein backdrop-filter → off
 * - prefers-reduced-transparency → off
 * - Bildrate in einer kurzen Messung < 30 fps → off, < 50 fps → lite
 * - Nicht-Chromium (keine SVG-Refraktion) bleibt full (Blur funktioniert), Refraktion wird separat abgeschaltet
 */
export async function detectFx(): Promise<"full" | "lite" | "off"> {
  const supports = CSS.supports("backdrop-filter", "blur(2px)") || CSS.supports("-webkit-backdrop-filter", "blur(2px)");
  if (!supports) return "off";
  if (window.matchMedia("(prefers-reduced-transparency: reduce)").matches) return "off";
  const fps = await measureFps(700);
  if (fps < 30) return "off";
  if (fps < 50) return "lite";
  return "full";
}

function measureFps(ms: number): Promise<number> {
  return new Promise((resolve) => {
    let frames = 0;
    const start = performance.now();
    const tick = (t: number) => {
      frames++;
      if (t - start < ms) requestAnimationFrame(tick);
      else resolve((frames * 1000) / (t - start));
    };
    requestAnimationFrame(tick);
  });
}
