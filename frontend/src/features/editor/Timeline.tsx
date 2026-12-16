import { ZoomIn, ZoomOut } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import WaveSurfer from "wavesurfer.js";
import RegionsPlugin, { type Region } from "wavesurfer.js/dist/plugins/regions.esm.js";
import TimelinePlugin from "wavesurfer.js/dist/plugins/timeline.esm.js";
import { Button, Slider } from "../../components/ui";
import { useAppearance } from "../../design/appearance";
import { fmtTime } from "../../lib/format";
import type { Analysis, AudioData, Clip } from "../../lib/types";
import { useEditor } from "./store";

const DRAFT = "__draft";

function cssVar(name: string) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

/** Waveform-Timeline (wavesurfer.js, BSD-3) mit Clip-Regionen, Entwurfsbereich, Kapiteln und Highlight-Heatmap. */
export function Timeline({ audio, analysis, clips, onClipChange, onSelect }: {
  audio: AudioData | undefined;
  analysis: Analysis | undefined;
  clips: Clip[];
  onClipChange: (id: string, start: number, end: number) => void;
  onSelect: (id: string | null) => void;
}) {
  const host = useRef<HTMLDivElement>(null);
  const ws = useRef<WaveSurfer | null>(null);
  const regions = useRef<ReturnType<typeof RegionsPlugin.create> | null>(null);
  const { video, duration, selectedId, inPoint, outPoint, set } = useEditor();
  const theme = useAppearance((s) => s.theme);
  const mode = useAppearance((s) => s.mode);
  const [zoom, setZoom] = useState(0);

  const peaks = useMemo(() => (audio ? [audio.peaks.map((p) => p / 100)] : undefined), [audio]);

  // wavesurfer an das Video-Element koppeln
  useEffect(() => {
    if (!host.current || !video || !peaks || !duration) return;
    const r = RegionsPlugin.create();
    const w = WaveSurfer.create({
      container: host.current,
      media: video,
      peaks,
      duration,
      height: 72,
      barWidth: 2,
      barGap: 1,
      barRadius: 2,
      normalize: true,
      cursorWidth: 2,
      waveColor: cssVar("--fg-subtle") || "#888",
      progressColor: cssVar("--accent") || "#0a84ff",
      cursorColor: cssVar("--fg") || "#fff",
      dragToSeek: true,
      autoScroll: true,
      autoCenter: false,
      plugins: [r, TimelinePlugin.create({ height: 16, style: { fontSize: "10px", color: cssVar("--fg-subtle") } })],
    });
    ws.current = w;
    regions.current = r;
    r.enableDragSelection({ color: "rgba(10,132,255,0.18)" });
    r.on("region-created", (reg: Region) => {
      if (reg.id.startsWith("region-")) {
        // Neuer Entwurf per Ziehen
        r.getRegions().filter((x) => x.id === DRAFT).forEach((x) => x.remove());
        reg.setOptions({ id: DRAFT, content: label("Neuer Clip") });
        set({ inPoint: reg.start, outPoint: reg.end, selectedId: null });
        onSelect(null);
      }
    });
    r.on("region-updated", (reg: Region) => {
      if (reg.id === DRAFT) set({ inPoint: reg.start, outPoint: reg.end });
      else onClipChange(reg.id, reg.start, reg.end);
    });
    r.on("region-clicked", (reg: Region, e: MouseEvent) => {
      e.stopPropagation();
      if (reg.id !== DRAFT && !reg.id.startsWith("ch_")) onSelect(reg.id);
      useEditor.getState().seek(reg.start);
    });
    return () => {
      w.destroy();
      ws.current = null;
      regions.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [video, peaks, duration, theme, mode]);

  // Regionen synchronisieren
  useEffect(() => {
    const r = regions.current;
    if (!r) return;
    const accent = cssVar("--accent") || "#0a84ff";
    const existing = new Map(r.getRegions().map((x) => [x.id, x]));
    const wanted = new Set<string>();
    for (const c of clips) {
      wanted.add(c.id);
      const sel = c.id === selectedId;
      const color = sel ? `color-mix(in srgb, ${accent} 34%, transparent)` : c.origin === "auto" ? "color-mix(in srgb, var(--fg) 9%, transparent)" : "color-mix(in srgb, var(--fg) 15%, transparent)";
      const reg = existing.get(c.id);
      if (reg) {
        if (Math.abs(reg.start - c.start) > 0.01 || Math.abs(reg.end - c.end) > 0.01) reg.setOptions({ start: c.start, end: c.end });
        reg.setOptions({ color });
      } else {
        r.addRegion({ id: c.id, start: c.start, end: c.end, color, drag: true, resize: true, content: label(c.title) });
      }
    }
    for (const ch of analysis?.chapters ?? []) {
      const id = `ch_${ch.start}`;
      wanted.add(id);
      if (!existing.has(id)) r.addRegion({ id, start: ch.start, color: accent, drag: false, resize: false, content: label(ch.title, true) });
    }
    if (inPoint != null && outPoint != null && outPoint > inPoint && !selectedId) {
      wanted.add(DRAFT);
      const d = existing.get(DRAFT);
      if (d) d.setOptions({ start: inPoint, end: outPoint });
      else r.addRegion({ id: DRAFT, start: inPoint, end: outPoint, color: "rgba(10,132,255,0.22)", drag: true, resize: true, content: label("Neuer Clip") });
    }
    for (const [id, reg] of existing) if (!wanted.has(id) && !id.startsWith("region-")) reg.remove();
  }, [clips, selectedId, inPoint, outPoint, analysis, video, peaks, duration, theme, mode]);

  useEffect(() => {
    if (!ws.current) return;
    try { ws.current.zoom(zoom); } catch { /* noch nicht geladen */ }
  }, [zoom]);

  return (
    <div className="col" style={{ gap: 6 }}>
      <Heat analysis={analysis} />
      <div className="timeline" ref={host} data-testid="timeline" />
      <div className="timeline-bar">
        <span className="subtle" style={{ fontSize: "var(--text-2xs)" }}>
          Ziehen = neuer Bereich · <span className="kbd">I</span>/<span className="kbd">O</span> In/Out · <span className="kbd">N</span> Clip anlegen · <span className="kbd">Space</span> Play
        </span>
        <span className="spacer" />
        {inPoint != null && outPoint != null && <span className="badge accent tnum">{fmtTime(inPoint, true)} – {fmtTime(outPoint, true)} · {(outPoint - inPoint).toFixed(1)} s</span>}
        <ZoomOut size={14} className="subtle" />
        <div style={{ width: 140 }}><Slider value={zoom} min={0} max={200} step={1} onChange={setZoom} label="Zoom" /></div>
        <ZoomIn size={14} className="subtle" />
        <Button size="sm" variant="ghost" onClick={() => setZoom(0)}>Alles</Button>
      </div>
    </div>
  );
}

function label(text: string, chapter = false) {
  const el = document.createElement("div");
  el.textContent = text;
  el.style.cssText = `font-size:10px;font-weight:600;padding:2px 6px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:180px;color:var(--fg);${chapter ? "opacity:.7" : ""}`;
  return el;
}

/** Highlight-Score als farbige Leiste über der Waveform. */
function Heat({ analysis }: { analysis: Analysis | undefined }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const seek = useEditor((s) => s.seek);
  const duration = useEditor((s) => s.duration);
  useEffect(() => {
    const c = ref.current;
    if (!c || !analysis?.score.length) return;
    const w = (c.width = Math.min(4000, analysis.score.length));
    c.height = 1;
    const ctx = c.getContext("2d")!;
    const img = ctx.createImageData(w, 1);
    const n = analysis.score.length;
    for (let x = 0; x < w; x++) {
      const v = analysis.score[Math.floor((x / w) * n)] ?? 0;
      const i = x * 4;
      img.data[i] = 255 * Math.min(1, v * 1.6);
      img.data[i + 1] = 120 + 80 * (1 - v);
      img.data[i + 2] = 255 * (1 - v);
      img.data[i + 3] = 40 + 215 * v;
    }
    ctx.putImageData(img, 0, 0);
  }, [analysis]);
  if (!analysis?.score.length) return null;
  return <canvas ref={ref} className="heat" title="Highlight-Score (klicken zum Springen)" style={{ cursor: "pointer" }}
    onClick={(e) => { const b = e.currentTarget.getBoundingClientRect(); seek(((e.clientX - b.left) / b.width) * duration); }} />;
}
