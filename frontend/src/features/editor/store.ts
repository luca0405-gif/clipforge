import { create } from "zustand";
import type { ExportSettings } from "../../lib/types";

export const DEFAULT_EXPORT: ExportSettings = {
  aspect: "9:16",
  layout: "blur",
  captions: "beast",
  glass_mode: "dark",
  quality: "max",
  normalize: true,
  volume: 1,
  focus_x: 0.5,
  focus_y: 0.5,
  content: null,
  facecam: null,
  facecam_ratio: 0.4,
  facecam_top: true,
  word_anim: "auto",
  caption_opts: null,
  resolution: "1080",
  sharpen: true,
  encoder_mode: "auto",
  headline: "",
};

type EditorState = {
  video: HTMLVideoElement | null;
  time: number;
  duration: number;
  playing: boolean;
  loop: boolean;
  inPoint: number | null;
  outPoint: number | null;
  selectedId: string | null;
  settings: ExportSettings;
  editRect: "facecam" | null;
  setVideo: (v: HTMLVideoElement | null) => void;
  set: (p: Partial<EditorState>) => void;
  setSettings: (p: Partial<ExportSettings>) => void;
  seek: (t: number) => void;
  toggle: () => void;
  reset: () => void;
};

export const useEditor = create<EditorState>((set, get) => ({
  video: null,
  time: 0,
  duration: 0,
  playing: false,
  loop: true,
  inPoint: null,
  outPoint: null,
  selectedId: null,
  settings: DEFAULT_EXPORT,
  editRect: null,
  setVideo: (video) => set({ video }),
  set: (p) => set(p),
  setSettings: (p) => set({ settings: { ...get().settings, ...p } }),
  seek: (t) => {
    const v = get().video;
    const d = get().duration || v?.duration || 0;
    const c = Math.max(0, Math.min(d || t, t));
    if (v) v.currentTime = c;
    set({ time: c });
  },
  toggle: () => {
    const v = get().video;
    if (!v) return;
    if (v.paused) void v.play();
    else v.pause();
  },
  reset: () => set({ time: 0, duration: 0, playing: false, inPoint: null, outPoint: null, selectedId: null, settings: DEFAULT_EXPORT, editRect: null }),
}));
