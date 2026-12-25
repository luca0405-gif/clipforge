import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Rocket, ScanFace } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { type ReactNode, useState } from "react";
import { toast } from "../../components/toasts";
import { Button, ErrorBox, Progress, Segmented, Slider, Switch } from "../../components/ui";
import { volumeLabel } from "../../components/Volume";
import { useMotion } from "../../design/motion";
import { api } from "../../lib/api";
import { fmtBytes } from "../../lib/format";
import { useJobs } from "../../lib/live";
import type { Clip, ExportSettings, Project } from "../../lib/types";
import { CaptionPanel } from "./CaptionPanel";
import { CaptionTextEditor } from "./CaptionTextEditor";
import { useEditor } from "./store";

const LAYOUTS: { id: ExportSettings["layout"]; label: string; icon: ReactNode; hint: string }[] = [
  { id: "blur", label: "Blur", icon: <LayoutIcon kind="blur" />, hint: "Ganzes Bild, unscharfer Hintergrund" },
  { id: "track", label: "Gesicht", icon: <LayoutIcon kind="track" />, hint: "Folgt automatisch dem Gesicht" },
  { id: "crop", label: "Crop", icon: <LayoutIcon kind="crop" />, hint: "Fester Ausschnitt – im Player ziehen" },
  { id: "split", label: "Facecam", icon: <LayoutIcon kind="split" />, hint: "Facecam oben, Gameplay unten" },
  { id: "fit", label: "Fit", icon: <LayoutIcon kind="fit" />, hint: "Ganzes Bild mit Balken" },
];

function LayoutIcon({ kind }: { kind: string }) {
  const s = { fill: "none", stroke: "currentColor", strokeWidth: 1.6 } as const;
  return (
    <svg viewBox="0 0 22 30">
      <rect x="1" y="1" width="20" height="28" rx="3" {...s} />
      {kind === "split" && <line x1="1" y1="12" x2="21" y2="12" {...s} />}
      {kind === "split" && <circle cx="11" cy="6.5" r="2.5" {...s} />}
      {kind === "track" && <><circle cx="11" cy="11" r="3" {...s} /><path d="M5 23c1.5-4 10.5-4 12 0" {...s} /></>}
      {kind === "crop" && <rect x="5" y="5" width="12" height="20" rx="1.5" {...s} strokeDasharray="2 2" />}
      {kind === "blur" && <><rect x="1" y="9" width="20" height="12" fill="currentColor" opacity=".35" /><rect x="1" y="9" width="20" height="12" {...s} /></>}
      {kind === "fit" && <rect x="1" y="10" width="20" height="10" {...s} />}
    </svg>
  );
}

export function ExportPanel({ project, clip }: { project: Project; clip: Clip | null }) {
  const { settings, setSettings, set, inPoint, outPoint } = useEditor();
  const qc = useQueryClient();
  const m = useMotion();
  const exportsQ = useQuery({ queryKey: ["exports", project.id], queryFn: () => api.exports(project.id) });
  const jobs = useJobs((s) => s.jobs);
  const range = clip ? { start: clip.start, end: clip.end } : inPoint != null && outPoint != null ? { start: inPoint, end: outPoint } : null;

  const run = useMutation({
    mutationFn: async () => {
      let target = clip;
      if (!target) {
        if (!range) throw new Error("Bitte zuerst einen Bereich wählen.");
        target = await api.createClip(project.id, { title: "Clip", start: range.start, end: range.end });
        qc.invalidateQueries({ queryKey: ["clips", project.id] });
        set({ selectedId: target.id });
      }
      return api.exportClip(target.id, settings);
    },
    onSuccess: () => {
      toast.info("Export gestartet", settings.quality === "max" ? "Maximale Qualität – das dauert etwas länger." : undefined);
      qc.invalidateQueries({ queryKey: ["exports"] });
      qc.invalidateQueries({ queryKey: ["clips", project.id] });
      qc.invalidateQueries({ queryKey: ["waiting"] });
    },
    onError: (e) => toast.error(e),
  });

  const [future, setFuture] = useState(false);
  const forAll = useMutation({
    mutationFn: () => api.applyWaiting(settings, future),
    onSuccess: (r) => {
      toast.success(r.updated === 1 ? "Für 1 wartenden Clip übernommen" : `Für ${r.updated} wartende Clips übernommen`, future ? "Gilt auch für künftige Clips aller Kanäle." : undefined);
      qc.invalidateQueries({ queryKey: ["waiting"] });
      qc.invalidateQueries({ queryKey: ["watches"] });
    },
    onError: (e) => toast.error(e),
  });

  const facecam = useMutation({
    mutationFn: () => api.detectFacecam(project.id, range?.start ?? 0, (range?.start ?? 0) + 20),
    onSuccess: (r) => {
      if (r.facecam) { setSettings({ facecam: r.facecam }); toast.success("Facecam erkannt", `Gesicht in ${Math.round(r.coverage * 100)} % der Frames (${r.detector}).`); }
      else toast.info("Keine Facecam gefunden", "Rechteck im Player bitte manuell aufziehen.");
    },
    onError: (e) => toast.error(e),
  });

  const clipExports = (exportsQ.data ?? []).filter((e) => !clip || e.clip_id === clip.id).slice(0, 4);

  return (
    <>
      <div className="opt-group">
        <span className="eyebrow">Format</span>
        <Segmented block label="Seitenverhältnis" value={settings.aspect} onChange={(aspect) => setSettings({ aspect, layout: aspect === "16:9" && settings.layout === "split" ? "fit" : settings.layout })}
          options={[{ value: "9:16", label: "9:16" }, { value: "1:1", label: "1:1" }, { value: "4:5", label: "4:5" }, { value: "16:9", label: "16:9" }]} />
      </div>

      <div className="opt-group">
        <span className="eyebrow">Layout</span>
        <div className="layout-grid">
          {LAYOUTS.map((l) => (
            <button key={l.id} className="layout-opt" aria-pressed={settings.layout === l.id} title={l.hint}
              onClick={() => setSettings({ layout: l.id })} disabled={settings.aspect === "16:9" && l.id === "split"}>
              {l.icon}{l.label}
            </button>
          ))}
        </div>
        <AnimatePresence initial={false}>
          {settings.layout === "crop" && (
            <motion.div key="crop" className="col" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }} transition={m.transition}>
              <span className="label">Horizontaler Ausschnitt</span>
              <Slider value={settings.focus_x} onChange={(focus_x) => setSettings({ focus_x })} label="Ausschnitt" />
            </motion.div>
          )}
          {settings.layout === "split" && (
            <motion.div key="split" className="col" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }} transition={m.transition}>
              <div className="row">
                <Button size="sm" onClick={() => facecam.mutate()} disabled={facecam.isPending}><ScanFace />{facecam.isPending ? "Sucht …" : "Facecam erkennen"}</Button>
                <span className="subtle" style={{ fontSize: "var(--text-2xs)" }}>oder Rechteck im Player ziehen</span>
              </div>
              <span className="label">Facecam-Höhe: {Math.round(settings.facecam_ratio * 100)} %</span>
              <Slider value={settings.facecam_ratio} min={0.2} max={0.6} onChange={(facecam_ratio) => setSettings({ facecam_ratio })} label="Facecam-Höhe" />
              <span className="label">Gameplay-Ausschnitt</span>
              <Slider value={settings.focus_x} onChange={(focus_x) => setSettings({ focus_x })} label="Gameplay-Ausschnitt" />
              <label className="row" style={{ fontSize: "var(--text-sm)" }}><Switch checked={settings.facecam_top} onChange={(facecam_top) => setSettings({ facecam_top })} label="Facecam oben" />Facecam oben</label>
            </motion.div>
          )}
        </AnimatePresence>
      </div>

      <div className="opt-group">
        <span className="eyebrow">Überschrift</span>
        <div className="field"><input value={settings.headline} maxLength={40} onChange={(e) => setSettings({ headline: e.target.value })}
          placeholder="2 bis 3 Wörter, leer = keine" aria-label="Überschrift" data-testid="headline" /></div>
        <span className="subtle" style={{ fontSize: "var(--text-2xs)" }}>Steht das ganze Video über dem Bild.</span>
      </div>

      <div className="opt-group">
        <span className="eyebrow">Lautstärke</span>
        <span className="label tnum">{volumeLabel(settings.volume)}</span>
        <Slider value={settings.volume} min={0} max={2} step={0.05} onChange={(volume) => setSettings({ volume })} label="Lautstärke im Video" />
        <span className="subtle" style={{ fontSize: "var(--text-2xs)" }}>Gilt für das fertige Video, 100 % ist die normale Lautstärke. Mehr als 100 % hörst du erst dort, nicht in der Vorschau.</span>
      </div>

      <CaptionPanel project={project} clip={clip} />
      {clip && settings.captions !== "none" && <CaptionTextEditor clip={clip} />}

      <div className="opt-group">
        <span className="eyebrow">Qualität</span>
        <Segmented block label="Qualität" value={settings.quality} onChange={(quality) => setSettings({ quality })}
          options={[{ value: "max", label: "Maximal", title: "Beste SDR-Quelle bis 4K, NVENC p7 Zwei-Pass bzw. x264 slow CRF 16, AAC 384k" }, { value: "high", label: "Hoch", title: "GPU-Encoder, CQ 19" }, { value: "fast", label: "Schnell" }]} />
        {settings.aspect !== "16:9" && (
          <>
            <span className="label">Auflösung</span>
            <Segmented block label="Auflösung" value={settings.resolution} onChange={(resolution) => setSettings({ resolution })}
              options={[{ value: "1080", label: "1080 × 1920", title: "Optimal für TikTok und Instagram Reels" },
                { value: "2160", label: "4K für Shorts", title: "2160 × 3840: YouTube vergibt für 4K-Uploads den besseren VP9/AV1-Encode" }]} />
          </>
        )}
        <span className="label">Encoder</span>
        <Segmented block label="Encoder" value={settings.encoder_mode} onChange={(encoder_mode) => setSettings({ encoder_mode })}
          options={[{ value: "auto", label: "Auto", title: "Grafikkarte, falls vorhanden, sonst CPU" }, { value: "gpu", label: "GPU", title: "NVENC / Quick Sync / AMF erzwingen" }, { value: "cpu", label: "CPU", title: "x264 – langsamer, minimal effizienter pro Bit" }]} />
        <label className="row" style={{ fontSize: "var(--text-sm)" }}><Switch checked={settings.normalize} onChange={(normalize) => setSettings({ normalize })} label="Lautheit normalisieren" />Lautheit normalisieren (−14 LUFS, zwei Durchgänge)</label>
        <label className="row" style={{ fontSize: "var(--text-sm)" }}><Switch checked={settings.sharpen} onChange={(sharpen) => setSettings({ sharpen })} label="Nachschärfen" />Nach Hochskalierung nachschärfen</label>
      </div>

      {clip?.waiting && (
        <div className="opt-group" data-testid="waiting-options">
          <span className="eyebrow">Wartender Clip</span>
          <span className="muted" style={{ fontSize: "var(--text-sm)" }}>Änderungen werden für diesen Clip gemerkt. Erstellt wird er erst mit dem Knopf unten.</span>
          <label className="row" style={{ fontSize: "var(--text-sm)" }}><Switch checked={future} onChange={setFuture} label="Auch für künftige Clips" />Auch für künftige Clips aller Kanäle</label>
          <Button onClick={() => forAll.mutate()} disabled={forAll.isPending || (settings.layout === "split" && !settings.facecam)}>Für alle wartenden Clips übernehmen</Button>
        </div>
      )}

      <div className="export-cta col">
        {run.error && <ErrorBox error={run.error as Error} />}
        <Button variant="primary" size="lg" onClick={() => run.mutate()} disabled={!range || run.isPending || (settings.layout === "split" && !settings.facecam)} data-testid="export">
          <Rocket />{clip?.waiting ? "Clip erstellen" : clip ? "Clip exportieren" : "Auswahl exportieren"}
        </Button>
      </div>

      {clipExports.length > 0 && (
        <div className="col">
          <span className="eyebrow">Letzte Exporte</span>
          {clipExports.map((e) => {
            const job = jobs[e.job_id];
            const running = e.status === "queued" || e.status === "running" || job?.status === "running";
            return (
              <motion.div key={e.id} layout className="job" {...m.list}>
                <div className="job-line">
                  <strong>{e.aspect}</strong>
                  <span className="muted grow">{running ? job?.stage || "Wartet" : e.status === "done" ? `${e.width}×${e.height} · ${fmtBytes(e.size_bytes)}` : e.error?.message || e.status}</span>
                  {e.status === "done" && <a className="btn sm icon ghost" href={api.exportFile(e.id, true)} aria-label="Herunterladen"><Download /></a>}
                </div>
                {running && <Progress value={job?.progress ?? 0} indeterminate={!job || job.status === "queued"} />}
              </motion.div>
            );
          })}
        </div>
      )}
    </>
  );
}
