/** Demo-Modus: Zuordnung von Projekten und Exporten zu den mitgelieferten Beispielmedien (Ordner ./demo/). */
const BASE = "./demo/";
const videos = new Map<string, "v1" | "v2">();
const exports = new Map<string, string>();

export const demoMedia = {
  register: (pid: string, v: "v1" | "v2") => void videos.set(pid, v),
  registerExport: (eid: string, file: string) => void exports.set(eid, file),
  videoOf: (pid: string) => videos.get(pid) ?? "v1",
  thumb: (v: "v1" | "v2") => `${BASE}${v === "v1" ? "p1" : "p2"}.jpg`,
  media: (pid: string) => `${BASE}${videos.get(pid) ?? "v1"}.mp4`,
  exportFile: (eid: string) => `${BASE}${exports.get(eid) ?? "export1"}.mp4`,
  exportThumb: (eid: string) => `${BASE}${exports.get(eid) ?? "export1"}.jpg`,
  captionPreview: (p: { style: string; glass?: string; aspect?: string; tile?: boolean }) => {
    const g = p.style === "glass" && p.glass === "light" ? "light" : "dark";
    return `${BASE}cap/${p.style}-${g}-${p.tile ? "tile" : (p.aspect ?? "9:16").replace(":", "x")}.jpg`;
  },
};
