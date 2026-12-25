import { useEffect, type RefObject } from "react";
import { create } from "zustand";
import { persist } from "zustand/middleware";

type ListenVolume = { level: number; muted: boolean; setLevel: (level: number) => void; toggleMute: () => void };

/** Lautstärke beim Anhören: eine für ganz ClipForge, im Browser gemerkt. Am fertigen Video ändert sie nichts. */
export const useListenVolume = create<ListenVolume>()(
  persist(
    (set, get) => ({
      level: 1,
      muted: false,
      setLevel: (level) => set({ level, muted: level === 0 }),
      toggleMute: () => set(get().level === 0 ? { level: 1, muted: false } : { muted: !get().muted }),
    }),
    { name: "clipforge.volume" },
  ),
);

/** Stellt ein Video auf die gemeinsame Lautstärke; `clip` ist die des Clips (über 100 % kann der Browser nicht). */
export function useApplyVolume(ref: RefObject<HTMLVideoElement | null>, clip = 1) {
  const { level, muted } = useListenVolume();
  useEffect(() => {
    if (!ref.current) return;
    ref.current.volume = level * Math.min(1, clip);
    ref.current.muted = muted;
  }, [ref, level, muted, clip]);
}
