import { create } from "zustand";

/** Läuft ClipForge eingebettet im LifeOS-Dashboard? (Die Klick-Demo läuft auch in einem Frame, zählt aber nicht.) */
export const EMBEDDED = import.meta.env.VITE_DEMO !== "1" && window.parent !== window;

/** Navigationspunkte, die das Dashboard selbst anbietet und die hier deshalb nicht doppelt erscheinen. */
export const useHiddenNav = create<{ hidden: string[] }>(() => ({ hidden: [] }));
