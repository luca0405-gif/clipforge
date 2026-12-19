import type { Transition } from "motion/react";
import { useMemo } from "react";
import { useAppearance } from "./appearance";

/** Liest die Bewegungs-Tokens (CSS-Variablen) des aktiven Themes. */
export function readMotionTokens() {
  const cs = getComputedStyle(document.documentElement);
  const num = (n: string, d: number) => {
    const v = parseFloat(cs.getPropertyValue(n));
    return Number.isFinite(v) ? v : d;
  };
  const bez = cs.getPropertyValue("--motion-bezier").split(",").map((x) => parseFloat(x));
  return {
    type: cs.getPropertyValue("--motion-type").trim() || "spring",
    stiffness: num("--motion-stiffness", 380),
    damping: num("--motion-damping", 32),
    mass: num("--motion-mass", 0.9),
    duration: num("--motion-duration", 0.42),
    bezier: (bez.length === 4 && bez.every(Number.isFinite) ? bez : [0.22, 1, 0.36, 1]) as [number, number, number, number],
    scaleIn: num("--motion-scale-in", 0.96),
    lift: num("--motion-lift", 8),
  };
}

/** Theme-abhängige Übergänge: Apple = straffe Springs, Xiaomi = weiche, längere Kurven. */
export function useMotion() {
  const theme = useAppearance((s) => s.theme);
  return useMemo(() => {
    const t = readMotionTokens();
    const transition: Transition =
      t.type === "tween"
        ? { type: "tween", duration: t.duration, ease: t.bezier }
        : { type: "spring", stiffness: t.stiffness, damping: t.damping, mass: t.mass };
    const quick: Transition =
      t.type === "tween" ? { type: "tween", duration: t.duration * 0.6, ease: t.bezier } : { type: "spring", stiffness: t.stiffness * 1.3, damping: t.damping * 1.1 };
    return {
      transition,
      quick,
      /** Overlay (Dialog, Popover): Ein-/Ausblenden mit Skalierung und leichtem Anheben */
      overlay: {
        initial: { opacity: 0, scale: t.scaleIn, y: t.lift, filter: "blur(6px)" },
        animate: { opacity: 1, scale: 1, y: 0, filter: "blur(0px)" },
        exit: { opacity: 0, scale: (1 + t.scaleIn) / 2, y: t.lift / 2, filter: "blur(4px)", transition: { duration: 0.16 } },
        transition,
      },
      list: {
        initial: { opacity: 0, y: t.lift },
        animate: { opacity: 1, y: 0 },
        exit: { opacity: 0, scale: 0.96 },
        transition,
      },
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [theme]);
}
