import { useQueryClient } from "@tanstack/react-query";
import { Clapperboard, FileVideo, HardDrive, MonitorPlay as Youtube, RotateCcw, Trash2, Tv, Undo2 } from "lucide-react";
import { motion } from "motion/react";
import { useNavigate } from "react-router";
import { toast } from "../../components/toasts";
import { Progress } from "../../components/ui";
import { api } from "../../lib/api";
import { useMotion } from "../../design/motion";
import { fmtRelative, fmtTime } from "../../lib/format";
import { useJobs } from "../../lib/live";
import type { Project } from "../../lib/types";

export const PLATFORM_ICON = { youtube: Youtube, twitch: Tv, local: FileVideo } as const;
export const STATUS: Record<Project["status"], { label: string; cls: string }> = {
  ingesting: { label: "Import läuft", cls: "accent" },
  ready: { label: "Bereit", cls: "" },
  analyzing: { label: "Analyse läuft", cls: "accent" },
  analyzed: { label: "Analysiert", cls: "success" },
  error: { label: "Fehler", cls: "danger" },
};

export function ProjectCard({ p }: { p: Project }) {
  const nav = useNavigate();
  const m = useMotion();
  const job = useJobs((s) => Object.values(s.jobs).find((j) => j.project_id === p.id && j.kind !== "render" && (j.status === "running" || j.status === "queued")));
  const qc = useQueryClient();
  const Icon = PLATFORM_ICON[p.platform] ?? Clapperboard;
  const remove = (e: React.SyntheticEvent) => {
    e.stopPropagation();
    if (!window.confirm(`„${p.title || p.url}“ löschen?\n\nDas Quellvideo, alle Clips und alle Exporte dieses Projekts werden entfernt.`)) return;
    api.deleteProject(p.id).then(() => { qc.invalidateQueries({ queryKey: ["projects"] }); qc.invalidateQueries({ queryKey: ["exports"] }); toast.success("Projekt gelöscht"); })
      .catch((err) => toast.error(err));
  };
  const restore = (e: React.SyntheticEvent) => {
    e.stopPropagation();
    api.updateClip(p.sorted_out_clip!, { waiting: true }).then(() => {
      void qc.invalidateQueries({ queryKey: ["projects"] }); void qc.invalidateQueries({ queryKey: ["waiting"] });
      toast.success("Zurückgeholt", "Der Clip wartet wieder auf der Seite „Live“.");
    }).catch((err) => toast.error(err));
  };
  const st = STATUS[p.status];
  return (
    <motion.button layout className="project-card glass refract" onClick={() => nav(`/p/${p.id}`)} {...m.list}
      whileHover={{ y: -3 }} data-testid="project-card">
      <div className="thumb">
        {p.thumbnail || p.has_proxy ? <img src={p.thumbnail || `/api/projects/${p.id}/thumb`} alt="" loading="lazy" referrerPolicy="no-referrer" />
          : <div style={{ display: "grid", placeItems: "center", height: "100%" }}><Icon size={30} className="subtle" /></div>}
        <span role="button" tabIndex={0} className="card-delete" aria-label="Projekt löschen" title="Projekt löschen" data-testid="delete-project"
          onClick={remove} onKeyDown={(e) => e.key === "Enter" && remove(e)}><Trash2 /></span>
        <span className={`badge ${st.cls}`}>{(p.status === "ingesting" || p.status === "analyzing") && <span className="dot pulse" />}{st.label}</span>
        {p.duration > 0 && <span className="badge duration tnum">{fmtTime(p.duration)}</span>}
      </div>
      <div className="meta">
        <div className="title">{p.title || p.url}</div>
        <div className="row subtle" style={{ fontSize: "var(--text-xs)" }}>
          <Icon size={13} /> <span className="grow" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{p.channel || p.platform}</span>
          <span>{p.clip_count ? `${p.clip_count} Clips · ` : ""}{fmtRelative(p.created_at)}</span>
        </div>
        {job && <div className="col" style={{ gap: 4, marginTop: 6 }}><Progress value={job.progress || 0} indeterminate={job.status === "queued"} /><span className="subtle" style={{ fontSize: "var(--text-2xs)" }}>{job.stage}</span></div>}
        {p.status === "error" && p.error && <span style={{ color: "var(--danger)", fontSize: "var(--text-xs)" }}>{p.error.message}</span>}
        {p.status === "error" && !job && (
          <span role="button" tabIndex={0} className="resume" data-testid="resume-project"
            onClick={(e) => { e.stopPropagation(); api.retryProject(p.id).then(() => toast.success("Wird fortgesetzt", "Download und Analyse laufen ab dem letzten Zwischenstand weiter.")).catch((err) => toast.error(err)); }}>
            <RotateCcw />Fortsetzen
          </span>
        )}
        {p.sorted_out_clip && (
          <span role="button" tabIndex={0} className="resume" onClick={restore} onKeyDown={(e) => e.key === "Enter" && restore(e)}><Undo2 />Zurückholen</span>
        )}
        {p.meta?.source_removed_at && !p.has_proxy && p.status !== "error" && !job && (
          <span className="subtle row" style={{ fontSize: "var(--text-2xs)", gap: 4 }} title="Beim Aufräumen entfernt – im Projekt neu ladbar"><HardDrive size={12} />Quelle ausgelagert</span>
        )}
      </div>
    </motion.button>
  );
}
