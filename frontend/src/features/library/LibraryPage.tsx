import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Captions, Download, FolderOpen, Gauge, Library, Link2, Pencil, RefreshCw, RotateCcw, Send, Trash2, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { toast } from "../../components/toasts";
import { Button, Dialog, Progress, Segmented, Slider, Tip } from "../../components/ui";
import { PreviewVideo, volumeLabel } from "../../components/Volume";
import { ViralityBadge, ViralityBreakdown, ViralityWhy } from "../../components/Virality";
import { useMotion } from "../../design/motion";
import { api } from "../../lib/api";
import { fmtBytes, fmtRelative, fmtTime } from "../../lib/format";
import { useJobs } from "../../lib/live";
import { draftsOf, UploadDialog, uploadLabel, useDrafts } from "./Upload";
import type { Calibration, Clip, Export, Published, ViralityInfo } from "../../lib/types";

const PLATFORM: Record<Published["platform"], string> = { youtube: "YouTube", tiktok: "TikTok", instagram: "Instagram" };
const fmtViews = (n: number | null | undefined) => (n == null ? "–" : new Intl.NumberFormat("de-DE", { notation: "compact", maximumFractionDigits: 1 }).format(n));

function FeedbackBar({ cal }: { cal: Calibration | undefined }) {
  const qc = useQueryClient();
  const refresh = useMutation({
    mutationFn: () => api.refreshFeedback(),
    onSuccess: (r) => { qc.setQueryData(["feedback"], r); qc.invalidateQueries({ queryKey: ["exports"] }); qc.invalidateQueries({ queryKey: ["clips"] }); toast.success("Aufrufe aktualisiert", `${r.refreshed} Exporte abgefragt.`); },
    onError: (e) => toast.error(e),
  });
  if (!cal) return null;
  const n = cal.samples_now ?? cal.samples;
  const pct = (v: number | null) => (v == null ? "–" : v.toFixed(2).replace(".", ","));
  return (
    <div className="glass row" style={{ padding: "10px 14px", borderRadius: "var(--radius-md)", gap: "var(--space-3)", flexWrap: "wrap" }} data-testid="feedback-bar">
      <Gauge size={18} />
      <span style={{ fontSize: "var(--text-sm)" }}><strong>Score-Feedback</strong>{" · "}
        {cal.calibrated ? <>kalibriert mit {n} echten Ergebnissen · Treffsicherheit {pct(cal.correlation_before)} → <strong>{pct(cal.correlation_after)}</strong></>
          : <>{n} von {cal.min_samples} veröffentlichten Clips mit Aufrufen – danach lernt der Score aus echten Zahlen</>}
      </span>
      <span className="spacer" />
      <Tip label="Aufrufe aller eingetragenen Links neu abrufen und neu kalibrieren"><Button size="sm" onClick={() => refresh.mutate()} disabled={refresh.isPending}><RefreshCw />{refresh.isPending ? "Lädt …" : "Aktualisieren"}</Button></Tip>
    </div>
  );
}

function PublishedSection({ ex }: { ex: Export }) {
  const qc = useQueryClient();
  const [url, setUrl] = useState("");
  const done = (e: Export) => { qc.setQueryData<Export[]>(["exports"], (old) => old?.map((x) => (x.id === e.id ? { ...x, ...e } : x))); qc.invalidateQueries({ queryKey: ["feedback"] }); };
  const add = useMutation({ mutationFn: () => api.addPublished(ex.id, url.trim()), onSuccess: (e) => { setUrl(""); done(e); }, onError: (e) => toast.error(e) });
  const refresh = useMutation({ mutationFn: () => api.refreshStats(ex.id), onSuccess: done, onError: (e) => toast.error(e) });
  const remove = useMutation({ mutationFn: (u: string) => api.removePublished(ex.id, u), onSuccess: done, onError: (e) => toast.error(e) });
  return (
    <div className="opt-group">
      <div className="row"><span className="eyebrow grow">Veröffentlicht</span>
        {ex.published.length > 0 && <Button size="sm" variant="ghost" onClick={() => refresh.mutate()} disabled={refresh.isPending}><RefreshCw />Aufrufe abrufen</Button>}
      </div>
      {ex.published.map((p) => (
        <div key={p.url} className="stat-row">
          <span className="badge">{PLATFORM[p.platform] ?? p.platform}</span>
          <span className="views tnum">{fmtViews(p.views)} Aufrufe</span>
          {p.likes != null && <span className="subtle tnum">{fmtViews(p.likes)} Likes</span>}
          {p.error ? <span style={{ color: "var(--danger)" }}>{p.error}</span> : p.fetched_at && <span className="subtle">{fmtRelative(p.fetched_at)}</span>}
          <span className="spacer" />
          <a className="btn sm icon ghost" href={p.url} target="_blank" rel="noreferrer" aria-label="Beitrag öffnen"><Link2 /></a>
          <Button size="sm" icon variant="ghost" aria-label="Link entfernen" onClick={() => remove.mutate(p.url)}><X /></Button>
        </div>
      ))}
      <div className="row">
        <div className="field grow"><Link2 /><input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="Link zum Short / TikTok / Reel" aria-label="Link zum veröffentlichten Beitrag"
          onKeyDown={(e) => e.key === "Enter" && url.trim() && add.mutate()} /></div>
        <Button onClick={() => add.mutate()} disabled={!url.trim() || add.isPending}>{add.isPending ? "Prüft …" : "Eintragen"}</Button>
      </div>
      <span className="subtle" style={{ fontSize: "var(--text-2xs)" }}>Die echten Aufrufe werden regelmäßig abgerufen und kalibrieren den Viralitäts-Score.</span>
    </div>
  );
}

function PostCopy({ clip }: { clip: Clip | undefined }) {
  const post = clip?.post;
  if (!post || !("title" in post) || !post.title) return null;
  const text = [post.title, "", post.description, "", post.hashtags.map((h) => `#${h}`).join(" ")].join("\n").trim();
  return (
    <div className="opt-group">
      <div className="row"><span className="eyebrow grow">Upload-Texte</span>
        <Button size="sm" variant="ghost" onClick={() => navigator.clipboard.writeText(text).then(() => toast.success("Kopiert"))}>Alles kopieren</Button></div>
      <strong style={{ fontSize: "var(--text-sm)" }}>{post.title}</strong>
      {post.description && <span className="muted" style={{ fontSize: "var(--text-sm)" }}>{post.description}</span>}
      <span style={{ fontSize: "var(--text-xs)", color: "var(--accent-strong)" }}>{post.hashtags.map((h) => `#${h}`).join(" ")}</span>
    </div>
  );
}

/** Lautstärke des fertigen Videos ändern; nur der Ton wird neu geschrieben. */
function FinishedVolume({ ex }: { ex: Export }) {
  const qc = useQueryClient();
  const saved = typeof ex.settings.volume === "number" ? ex.settings.volume : 1;
  const [value, setValue] = useState(saved);
  useEffect(() => setValue(saved), [saved, ex.id]);
  const save = useMutation({
    mutationFn: () => api.exportVolume(ex.id, value),
    onSuccess: (e) => { qc.setQueryData<Export[]>(["exports"], (old) => old?.map((x) => (x.id === e.id ? { ...x, path: e.path, size_bytes: e.size_bytes, settings: e.settings } : x))); toast.success("Lautstärke geändert", "Gilt jetzt im fertigen Video, auch beim Herunterladen."); },
    onError: (e) => toast.error(e),
  });
  return (
    <div className="opt-group">
      <span className="eyebrow">Lautstärke im Video</span>
      <div className="row" style={{ gap: "var(--space-3)" }}>
        <span className="tnum" style={{ minWidth: 48, fontSize: "var(--text-sm)" }}>{volumeLabel(value)}</span>
        <div className="grow"><Slider value={value} max={2} step={0.05} onChange={setValue} label="Lautstärke im fertigen Video" /></div>
        <Button size="sm" onClick={() => save.mutate()} disabled={value === saved || save.isPending}>{save.isPending ? "Ändert …" : "Übernehmen"}</Button>
      </div>
    </div>
  );
}

export function LibraryPage() {
  const qc = useQueryClient();
  const nav = useNavigate();
  const m = useMotion();
  const exportsQ = useQuery({ queryKey: ["exports"], queryFn: () => api.exports() });
  const jobs = useJobs((s) => s.jobs);
  const [open, setOpen] = useState<Export | null>(null);
  const [upload, setUpload] = useState<Export | null>(null);
  const drafts = useDrafts();
  const [filter, setFilter] = useState<"all" | "9:16" | "1:1" | "16:9">("all");
  const [sort, setSort] = useState<"viral" | "new">("viral");
  const feedbackQ = useQuery({ queryKey: ["feedback"], queryFn: () => api.feedback() });
  const clipQ = useQuery({ queryKey: ["clips", open?.project_id], queryFn: () => api.clips(open!.project_id), enabled: !!open });
  const del = useMutation({
    mutationFn: (id: string) => api.deleteExport(id),
    onSuccess: () => { setOpen(null); qc.invalidateQueries({ queryKey: ["exports"] }); },
    onError: (e) => toast.error(e),
  });
  const list = (exportsQ.data ?? []).filter((e) => filter === "all" || e.aspect === filter)
    .sort((a, b) => (sort === "viral" ? b.virality - a.virality : b.created_at.localeCompare(a.created_at)));
  const rank = new Map([...(exportsQ.data ?? [])].sort((a, b) => b.virality - a.virality).map((e, i) => [e.id, i + 1]));
  const openNow = open ? exportsQ.data?.find((e) => e.id === open.id) ?? open : null;

  return (
    <div className="page-inner">
      <div className="row">
        <Segmented value={filter} onChange={setFilter} label="Format" options={[
          { value: "all", label: "Alle" }, { value: "9:16", label: "9:16" }, { value: "1:1", label: "1:1" }, { value: "16:9", label: "16:9" },
        ]} />
        <Segmented value={sort} onChange={setSort} label="Sortierung" options={[{ value: "viral", label: "Viralste zuerst" }, { value: "new", label: "Neueste" }]} />
        <span className="spacer" />
        <span className="subtle" style={{ fontSize: "var(--text-xs)" }}>{list.length} Exporte</span>
      </div>
      <FeedbackBar cal={feedbackQ.data} />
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
                            : <div className="col" style={{ alignItems: "center", gap: 8, textAlign: "center" }}>
                                <span style={{ color: "var(--danger)", fontSize: "var(--text-xs)" }}>{e.status === "cancelled" ? "Abgebrochen" : e.error?.message ?? e.status}</span>
                                <span role="button" tabIndex={0} className="btn sm primary" data-testid="resume-export"
                                  onClick={(ev) => { ev.stopPropagation(); api.resumeExport(e.id).then(() => { toast.success("Export wird fortgesetzt", "Fertige Zwischenschritte werden übersprungen."); qc.invalidateQueries({ queryKey: ["exports"] }); }).catch((err) => toast.error(err)); }}>
                                  <RotateCcw />Fortsetzen
                                </span>
                                <span role="button" tabIndex={0} className="btn sm ghost" data-testid="delete-export"
                                  onClick={(ev) => { ev.stopPropagation(); if (window.confirm("Diesen Export löschen?")) del.mutate(e.id); }}>
                                  <Trash2 />Löschen
                                </span>
                              </div>}
                        </div>}
                    {!busy && <span role="button" tabIndex={0} className="card-delete" aria-label="Export löschen" title="Export löschen" data-testid="delete-export-card"
                      onClick={(ev) => { ev.stopPropagation(); if (window.confirm(`„${e.title}“ löschen?`)) del.mutate(e.id); }}><Trash2 /></span>}
                    <span className="badge">{e.aspect}</span>
                    {e.duration > 0 && <span className="badge duration tnum">{fmtTime(e.duration)}</span>}
                    {e.virality > 0 && <ViralityBadge score={e.virality} rank={sort === "viral" ? rank.get(e.id) : undefined} />}
                  </div>
                  <div className="meta">
                    <strong style={{ fontSize: "var(--text-sm)" }}>{e.title}</strong>
                    <span className="subtle" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{e.project_title}</span>
                    <span className="subtle">{e.status === "done" ? `${e.width}×${e.height} · ${fmtBytes(e.size_bytes)} · ` : ""}{fmtRelative(e.created_at)}</span>
                    {e.status === "done" && <ViralityWhy info={e.virality_info} max={1} />}
                    {e.published.some((p) => p.views != null) && <span className="subtle tnum">{fmtViews(e.published.reduce((s, p) => s + (p.views ?? 0), 0))} echte Aufrufe</span>}
                    {e.status === "done" && <span role="button" tabIndex={0} className={`btn sm lib-upload${/ochladen/.test(uploadLabel(draftsOf(drafts.data, e.id))) ? " primary" : ""}`} data-testid="upload-card"
                      onKeyDown={(ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); ev.stopPropagation(); setUpload(e); } }}
                      onClick={(ev) => { ev.stopPropagation(); setUpload(e); }}><Send />{uploadLabel(draftsOf(drafts.data, e.id))}</span>}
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
            <div className="lib-detail">
              <div className="col" style={{ gap: "var(--space-3)", minWidth: 0 }}>
              <PreviewVideo src={`${api.exportFile(open.id)}?v=${encodeURIComponent(String((openNow ?? open).settings.volume ?? 1))}`} />
              {openNow && <FinishedVolume ex={openNow} />}
            <div className="row" style={{ flexWrap: "wrap" }}>
              <span className="badge">{open.width}×{open.height}</span>
              <span className="badge">{fmtBytes(open.size_bytes)}</span>
              {typeof open.settings.encoder === "string" && <span className="badge">{open.settings.encoder}</span>}
              {typeof open.settings.quality === "string" && <span className="badge accent">{({ max: "Maximale Qualität", high: "Hohe Qualität", fast: "Schnell" } as Record<string, string>)[open.settings.quality] ?? open.settings.quality}</span>}
              <span className="spacer" />
              <Button variant="primary" onClick={() => setUpload(open)}><Send />{uploadLabel(draftsOf(drafts.data, open.id))}</Button>
              <a className="btn" href={api.exportFile(open.id, true)}><Download />Herunterladen</a>
              {open.srt_path && <a className="btn" href={api.exportSrt(open.id)}><Captions />SRT</a>}
              <Button onClick={() => api.openFolder(open.id).catch((e) => toast.error(e))}><FolderOpen />Ordner</Button>
              <Button onClick={() => nav(`/p/${open.project_id}`)}><Pencil />Nachbearbeiten</Button>
              <Button variant="danger" onClick={() => del.mutate(open.id)}><Trash2 />Löschen</Button>
            </div>
              </div>
              <div className="lib-side col">
            {openNow && "score" in openNow.virality_info && <div className="opt-group"><span className="eyebrow">Viralität – Begründung</span><ViralityBreakdown info={openNow.virality_info as ViralityInfo} /></div>}
            <PostCopy clip={clipQ.data?.find((c) => c.id === open.clip_id)} />
            {openNow && <PublishedSection ex={openNow} />}
              </div>
            </div>
          </>
        )}
      </Dialog>
      <UploadDialog ex={upload} onClose={() => setUpload(null)} />
    </div>
  );
}
