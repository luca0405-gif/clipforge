import { Activity, ChevronDown, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { useMotion } from "../design/motion";
import { api } from "../lib/api";
import { useJobs } from "../lib/live";
import { Button, Progress } from "./ui";

const LABEL = { ingest: "Import", analyze: "Analyse", render: "Export" } as const;

export function JobsDock() {
  const jobs = useJobs((s) => s.jobs);
  const [open, setOpen] = useState(true);
  const m = useMotion();
  const active = Object.values(jobs).filter((j) => j.status === "running" || j.status === "queued")
    .sort((a, b) => (a.created_at < b.created_at ? -1 : 1));
  const overall = active.length ? active.reduce((s, j) => s + (j.progress || 0), 0) / active.length : 0;
  return (
    <AnimatePresence>
      {active.length > 0 && (
        <motion.div className="dock glass strong refract" layout initial={{ opacity: 0, y: 30, scale: 0.9 }} animate={{ opacity: 1, y: 0, scale: 1 }}
          exit={{ opacity: 0, y: 20, scale: 0.92 }} transition={m.transition} data-testid="jobs-dock">
          <button className="dock-head" onClick={() => setOpen(!open)}>
            <Activity size={16} style={{ color: "var(--accent)" }} />
            <strong style={{ fontSize: "var(--text-sm)" }}>{active.length} {active.length === 1 ? "Aufgabe" : "Aufgaben"}</strong>
            <span className="muted tnum" style={{ fontSize: "var(--text-xs)" }}>{Math.round(overall * 100)} %</span>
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
              </motion.div>
            )}
          </AnimatePresence>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
