import { Activity, ChevronDown, RotateCcw, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { useLocation } from "react-router";
import { useMotion } from "../design/motion";
import { toast } from "./toasts";
import { api } from "../lib/api";
import { useJobs } from "../lib/live";
import { Button, Progress } from "./ui";

const LABEL = { ingest: "Import", analyze: "Analyse", render: "Export", captions: "Untertitel-Text" } as const;

export function JobsDock() {
  const jobs = useJobs((s) => s.jobs);
  // Auf dem Handy eingeklappt starten, damit das Dock keine Inhalte verdeckt
  // Auf dem Handy und im Editor eingeklappt, damit das Dock nichts verdeckt (z. B. „Clip exportieren“)
  const inEditor = useLocation().pathname.startsWith("/p/");
  const [openPref, setOpen] = useState<boolean | null>(null);
  const open = openPref ?? (typeof window !== "undefined" && window.innerWidth > 720 && !inEditor);
  const m = useMotion();
  const active = Object.values(jobs).filter((j) => j.status === "running" || j.status === "queued")
    .sort((a, b) => (a.created_at < b.created_at ? -1 : 1));
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const dayAgo = new Date(Date.now() - 864e5).toISOString();
  // Abgebrochene/fehlgeschlagene Jobs der letzten 24 h bleiben sichtbar und lassen sich ab dem Zwischenstand fortsetzen
  const failed = Object.values(jobs).filter((j) => (j.status === "error" || j.status === "cancelled") && !hidden.has(j.id)
    && (j.created_at ?? "") > dayAgo && (j.kind as string) !== "live_clip").slice(0, 5);
  const all = [...active, ...failed];
  const overall = active.length ? active.reduce((s, j) => s + (j.progress || 0), 0) / active.length : 0;
  const resume = (id: string) => api.resumeJob(id).then((j) => { useJobs.getState().upsert(j); toast.success("Wird fortgesetzt", "Es geht ab dem letzten Zwischenstand weiter."); }).catch((e) => toast.error(e));
  return (
    <AnimatePresence>
      {all.length > 0 && (
        <motion.div className="dock glass strong refract" layout initial={{ opacity: 0, y: 30, scale: 0.9 }} animate={{ opacity: 1, y: 0, scale: 1 }}
          exit={{ opacity: 0, y: 20, scale: 0.92 }} transition={m.transition} data-testid="jobs-dock">
          <button className="dock-head" onClick={() => setOpen(!open)}>
            <Activity size={16} style={{ color: "var(--accent)" }} />
            <strong style={{ fontSize: "var(--text-sm)" }}>{active.length ? `${active.length} ${active.length === 1 ? "Aufgabe" : "Aufgaben"}` : "Unterbrochen"}</strong>
            {active.length > 0 && <span className="muted tnum" style={{ fontSize: "var(--text-xs)" }}>{Math.round(overall * 100)} %</span>}
            {failed.length > 0 && <span className="badge danger">{failed.length} unterbrochen</span>}
            <span className="spacer" />
            <motion.span animate={{ rotate: open ? 0 : 180 }} transition={m.quick}><ChevronDown size={16} /></motion.span>
          </button>
          <AnimatePresence initial={false}>
            {open && (
              <motion.div className="dock-list" initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={m.transition}>
                {active.map((j) => (
                  <motion.div key={j.id} className="job" layout {...m.list}>
                    <div className="job-line">
                      <strong>{LABEL[j.kind] ?? j.kind}</strong>
                      <span className="muted grow" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{j.stage}</span>
                      <span className="tnum muted">{Math.round((j.progress || 0) * 100)} %</span>
                      <Button size="sm" icon variant="ghost" aria-label="Abbrechen" onClick={() => api.cancelJob(j.id)}><X /></Button>
                    </div>
                    <Progress value={j.progress || 0} indeterminate={j.status === "queued"} />
                  </motion.div>
                ))}
                {failed.map((j) => (
                  <motion.div key={j.id} className="job failed" layout {...m.list} data-testid="failed-job">
                    <div className="job-line">
                      <strong>{LABEL[j.kind] ?? j.kind}</strong>
                      <span className="muted grow" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={j.error?.message}>
                        {j.status === "cancelled" ? "Abgebrochen" : j.error?.message ?? "Fehler"} · {Math.round((j.progress || 0) * 100)} %
                      </span>
                      <Button size="sm" variant="primary" onClick={() => resume(j.id)} data-testid="resume-job"><RotateCcw />Fortsetzen</Button>
                      <Button size="sm" icon variant="ghost" aria-label="Ausblenden" onClick={() => setHidden(new Set([...hidden, j.id]))}><X /></Button>
                    </div>
                  </motion.div>
                ))}
              </motion.div>
            )}
          </AnimatePresence>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
