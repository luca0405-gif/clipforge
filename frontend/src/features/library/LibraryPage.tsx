import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Captions, Download, FolderOpen, Library, Pencil, Trash2 } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { toast } from "../../components/toasts";
import { Button, Dialog, Progress, Segmented } from "../../components/ui";
import { useMotion } from "../../design/motion";
import { api } from "../../lib/api";
import { fmtBytes, fmtRelative, fmtTime } from "../../lib/format";
import { useJobs } from "../../lib/live";
import type { Export } from "../../lib/types";

export function LibraryPage() {
  const qc = useQueryClient();
  const nav = useNavigate();
  const m = useMotion();
  const exportsQ = useQuery({ queryKey: ["exports"], queryFn: () => api.exports() });
  const jobs = useJobs((s) => s.jobs);
  const [open, setOpen] = useState<Export | null>(null);
  const [filter, setFilter] = useState<"all" | "9:16" | "1:1" | "16:9">("all");
  const del = useMutation({
    mutationFn: (id: string) => api.deleteExport(id),
    onSuccess: () => { setOpen(null); qc.invalidateQueries({ queryKey: ["exports"] }); },
    onError: (e) => toast.error(e),
  });
  const list = (exportsQ.data ?? []).filter((e) => filter === "all" || e.aspect === filter);

  return (
    <div className="page-inner">
      <div className="row">
        <Segmented value={filter} onChange={setFilter} label="Format" options={[
          { value: "all", label: "Alle" }, { value: "9:16", label: "9:16" }, { value: "1:1", label: "1:1" }, { value: "16:9", label: "16:9" },
        ]} />
        <span className="spacer" />
        <span className="subtle" style={{ fontSize: "var(--text-xs)" }}>{list.length} Exporte</span>
      </div>
      {list.length === 0 ? (
        <div className="empty glass subtle"><Library /><div>Noch keine Exporte. Clips im Editor exportieren.</div></div>
      ) : (
        <div className="lib-grid">
          <AnimatePresence>
            {list.map((e) => {
              const job = jobs[e.job_id];
              const busy = e.status === "queued" || e.status === "running";
              return (
                <motion.button key={e.id} layout className="lib-card glass refract" {...m.list} whileHover={{ y: -3 }}
                  onClick={() => e.status === "done" && setOpen(e)} data-testid="export-card">
                  <div className={`thumb r-${e.aspect.replace(":", "-")}`}>
                    {e.status === "done" && e.thumb_path ? <img src={api.exportThumb(e.id)} alt="" loading="lazy" />
                      : <div style={{ display: "grid", placeItems: "center", height: "100%", padding: 16 }}>
                          {busy ? <div className="col" style={{ width: "100%" }}><Progress value={job?.progress ?? 0} indeterminate={!job} /><span className="subtle" style={{ fontSize: "var(--text-2xs)" }}>{job?.stage ?? "Wartet"}</span></div>
                            : <span style={{ color: "var(--danger)", fontSize: "var(--text-xs)" }}>{e.error?.message ?? e.status}</span>}
                        </div>}
                    <span className="badge">{e.aspect}</span>
                    {e.duration > 0 && <span className="badge duration tnum">{fmtTime(e.duration)}</span>}
                  </div>
                  <div className="meta">
                    <strong style={{ fontSize: "var(--text-sm)" }}>{e.title}</strong>
                    <span className="subtle" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{e.project_title}</span>
                    <span className="subtle">{e.status === "done" ? `${e.width}×${e.height} · ${fmtBytes(e.size_bytes)} · ` : ""}{fmtRelative(e.created_at)}</span>
                  </div>
                </motion.button>
              );
            })}
          </AnimatePresence>
        </div>
      )}
      <Dialog open={!!open} onOpenChange={(o) => !o && setOpen(null)} wide title={open?.title ?? ""}>
        {open && (
          <>
            <video className="preview-video" src={api.exportFile(open.id)} controls autoPlay playsInline />
            <div className="row" style={{ flexWrap: "wrap" }}>
              <span className="badge">{open.width}×{open.height}</span>
              <span className="badge">{fmtBytes(open.size_bytes)}</span>
              {typeof open.settings.encoder === "string" && <span className="badge">{open.settings.encoder}</span>}
              {typeof open.settings.quality === "string" && <span className="badge accent">{({ max: "Maximale Qualität", high: "Hohe Qualität", fast: "Schnell" } as Record<string, string>)[open.settings.quality] ?? open.settings.quality}</span>}
              <span className="spacer" />
              <a className="btn primary" href={api.exportFile(open.id, true)}><Download />Herunterladen</a>
              {open.srt_path && <a className="btn" href={api.exportSrt(open.id)}><Captions />SRT</a>}
              <Button onClick={() => api.openFolder(open.id).catch((e) => toast.error(e))}><FolderOpen />Ordner</Button>
              <Button onClick={() => nav(`/p/${open.project_id}`)}><Pencil />Nachbearbeiten</Button>
              <Button variant="danger" onClick={() => del.mutate(open.id)}><Trash2 />Löschen</Button>
            </div>
          </>
        )}
      </Dialog>
    </div>
  );
}
