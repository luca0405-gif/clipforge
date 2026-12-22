import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Clapperboard, DownloadCloud, FileText, HardDrive, Rocket, RotateCcw, Send, Trash2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { toast } from "../../components/toasts";
import { Button, ErrorBox, Progress, Segmented } from "../../components/ui";
import { api } from "../../lib/api";
import { fmtTime } from "../../lib/format";
import { useJobs } from "../../lib/live";
import type { Clip, ExportSettings } from "../../lib/types";
import { ClipList } from "./ClipList";
import { ExportPanel } from "./ExportPanel";
import { Player } from "./Player";
import { DEFAULT_EXPORT, useEditor } from "./store";
import { Timeline } from "./Timeline";
import { TranscriptPanel } from "./TranscriptPanel";
import { UploadPanel } from "./UploadPanel";

type Tab = "clips" | "transcript" | "upload" | "export";

export function EditorPage() {
  const { id = "" } = useParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [query] = useSearchParams();
  const [tab, setTab] = useState<Tab>(query.get("tab") === "export" ? "export" : "clips");
  const ed = useEditor();

  const project = useQuery({
    queryKey: ["project", id], queryFn: () => api.project(id),
    refetchInterval: (q) => (q.state.data && ["ingesting", "analyzing"].includes(q.state.data.status) ? 3000 : false),
  });
  const p = project.data;
  const clips = useQuery({ queryKey: ["clips", id], queryFn: () => api.clips(id), enabled: !!p });
  const audio = useQuery({ queryKey: ["audio", id], queryFn: () => api.audio(id), enabled: !!p?.has_proxy, staleTime: Infinity });
  const analysis = useQuery({ queryKey: ["analysis", id], queryFn: () => api.analysis(id), enabled: !!p?.has_analysis, retry: false });
  const job = useJobs((s) => Object.values(s.jobs).find((j) => j.project_id === id && j.kind !== "render" && (j.status === "running" || j.status === "queued")));

  // Beim Öffnen den viralsten Clip vorauswählen, damit Upload und Export sofort nutzbar sind
  const autoPicked = useRef<string | null>(null);
  useEffect(() => {
    const list = clips.data;
    if (!list?.length || autoPicked.current === id || useEditor.getState().selectedId) return;
    autoPicked.current = id;
    const top = list.find((c) => c.waiting) ?? [...list].sort((a, b) => b.virality - a.virality)[0];
    useEditor.setState({ selectedId: top.id, inPoint: top.start, outPoint: top.end });
  }, [clips.data, id]);

  const selected = useMemo(() => clips.data?.find((c) => c.id === ed.selectedId) ?? null, [clips.data, ed.selectedId]);

  // Exporteinstellungen des gewählten Clips übernehmen
  useEffect(() => {
    if (selected) useEditor.setState({ settings: { ...DEFAULT_EXPORT, ...useEditor.getState().settings, headline: "", ...selected.settings } });
  }, [selected?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // Wartender Clip: Änderungen gleich merken, damit „Erstellen“ in der Übersicht sie benutzt
  const waitingId = selected?.waiting ? selected.id : null;
  useEffect(() => {
    if (!waitingId) return;
    let timer = 0;
    let latest: ExportSettings | null = null;
    const save = () => {
      window.clearTimeout(timer);
      if (!latest) return;
      const settings = latest;
      latest = null;
      qc.setQueryData<Clip[]>(["clips", id], (old) => old?.map((c) => (c.id === waitingId ? { ...c, settings } : c)));
      api.updateClip(waitingId, { settings }).then(() => qc.invalidateQueries({ queryKey: ["waiting"] })).catch((e) => toast.error(e));
    };
    const off = useEditor.subscribe((s, before) => {
      if (s.settings === before.settings) return;
      latest = s.settings;
      window.clearTimeout(timer);
      timer = window.setTimeout(save, 400);
    });
    return () => { off(); save(); };
  }, [waitingId, id, qc]);
  // Erst nach dem Speichern oben zurücksetzen (Aufräumen läuft in dieser Reihenfolge)
  useEffect(() => () => useEditor.getState().reset(), [id]);

  const invalidateClips = () => qc.invalidateQueries({ queryKey: ["clips", id] });
  const createClip = useMutation({
    mutationFn: () => api.createClip(id, { title: `Clip ${(clips.data?.length ?? 0) + 1}`, start: ed.inPoint!, end: ed.outPoint! }),
    onSuccess: (c) => { invalidateClips(); useEditor.setState({ selectedId: c.id }); toast.success("Clip angelegt", `${fmtTime(c.start)} – ${fmtTime(c.end)}`); },
    onError: (e) => toast.error(e),
  });
  const analyze = useMutation({ mutationFn: () => api.analyze(id, { transcribe: true }), onError: (e) => toast.error(e) });
  const retry = useMutation({ mutationFn: () => api.retryProject(id), onSuccess: () => project.refetch(), onError: (e) => toast.error(e) });
  const restore = useMutation({ mutationFn: () => api.restoreMedia(id), onSuccess: () => project.refetch(), onError: (e) => toast.error(e) });
  const remove = useMutation({ mutationFn: () => window.confirm("Projekt löschen?\n\nDas Quellvideo, alle Clips und alle Exporte dieses Projekts werden entfernt.") ? api.deleteProject(id) : Promise.reject(null), onError: (e) => e && toast.error(e), onSuccess: () => { qc.invalidateQueries({ queryKey: ["projects"] }); nav("/projects"); } });

  // Regionen-Änderungen gebündelt speichern
  const pending = useRef<Map<string, number>>(new Map());
  const onClipChange = useCallback((cid: string, start: number, end: number) => {
    qc.setQueryData<Clip[]>(["clips", id], (old) => old?.map((c) => (c.id === cid ? { ...c, start, end } : c)));
    if (cid === useEditor.getState().selectedId) useEditor.setState({ inPoint: start, outPoint: end });
    window.clearTimeout(pending.current.get(cid));
    pending.current.set(cid, window.setTimeout(() => api.updateClip(cid, { start, end }).catch((e) => toast.error(e)), 400));
  }, [id, qc]);

  // Tastenkürzel
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable) return;
      const s = useEditor.getState();
      const step = e.shiftKey ? 5 : 1;
      switch (e.key) {
        case " ": e.preventDefault(); s.toggle(); break;
        case "ArrowLeft": e.preventDefault(); s.seek(s.time - step); break;
        case "ArrowRight": e.preventDefault(); s.seek(s.time + step); break;
        case ",": s.seek(s.time - 1 / 30); break;
        case ".": s.seek(s.time + 1 / 30); break;
        case "i": case "I": s.set({ inPoint: s.time, outPoint: s.outPoint != null && s.outPoint > s.time ? s.outPoint : Math.min(s.duration, s.time + 30), selectedId: null }); break;
        case "o": case "O": if (s.inPoint != null && s.time > s.inPoint) s.set({ outPoint: s.time }); break;
        case "n": case "N": if (s.inPoint != null && s.outPoint != null && !s.selectedId) createClip.mutate(); break;
        case "l": case "L": s.set({ loop: !s.loop }); break;
        case "Escape": s.set({ selectedId: null }); break;
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [createClip]);

  if (project.error) return <div className="page-inner"><ErrorBox error={project.error as Error} /></div>;
  if (!p) return <div className="page-inner"><Progress value={0} indeterminate /></div>;

  if (!p.has_proxy) {
    return (
      <div className="page-inner">
        <div className="card glass refract col" style={{ gap: "var(--space-4)", maxWidth: 720, margin: "10vh auto 0", width: "100%" }}>
          <div className="row"><Clapperboard size={20} /><h2 className="grow">{p.title || "Import"}</h2></div>
          {p.status === "error" && p.error ? (
            <ErrorBox error={p.error} action={<Button size="sm" onClick={() => retry.mutate()} data-testid="resume-project"><RotateCcw />Fortsetzen</Button>} />
          ) : p.meta.source_removed_at && !job ? (
            <>
              <div className="notice" data-testid="source-removed"><HardDrive size={18} />
                <span className="grow">Die Arbeitskopie wurde beim automatischen Aufräumen entfernt, um Speicher zu sparen. Analyse, Clips, Scores und Exporte sind erhalten.</span>
              </div>
              <Button variant="primary" onClick={() => restore.mutate()} disabled={restore.isPending} data-testid="restore-media"><DownloadCloud />Quelle neu laden</Button>
            </>
          ) : (
            <>
              <Progress value={job?.progress ?? 0} indeterminate={!job || job.status === "queued"} />
              <span className="muted" style={{ fontSize: "var(--text-sm)" }}>{job?.stage || "Wartet auf Start"} · {Math.round((job?.progress ?? 0) * 100)} %</span>
              <span className="subtle" style={{ fontSize: "var(--text-xs)" }}>Es wird eine kleine Arbeitskopie für Vorschau und Analyse geladen. Der Export nutzt später die Originalquelle in bester Qualität.</span>
            </>
          )}
          <div className="row"><Button variant="ghost" onClick={() => nav("/projects")}><ArrowLeft />Zurück</Button><span className="spacer" /><Button variant="danger" onClick={() => remove.mutate()}><Trash2 />Löschen</Button></div>
        </div>
      </div>
    );
  }

  const analyzing = p.status === "analyzing" || job?.kind === "analyze";
  return (
    <div className="editor">
      <section className="stage glass refract">
        <Player project={p} clipRange={selected ? { start: selected.start, end: selected.end } : ed.inPoint != null && ed.outPoint != null ? { start: ed.inPoint, end: ed.outPoint } : null} />
      </section>
      <section className="timeline-panel glass refract">
        <div className="row">
          <strong className="grow" style={{ fontSize: "var(--text-sm)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{p.title}</strong>
          {analyzing && <span className="badge accent"><span className="dot pulse" />{job?.stage || "Analyse"} {job ? `${Math.round(job.progress * 100)} %` : ""}</span>}
          <span className="subtle" style={{ fontSize: "var(--text-xs)" }}>{p.channel}</span>
          <Button size="sm" icon variant="ghost" aria-label="Projekt löschen" title="Projekt löschen" onClick={() => remove.mutate()} data-testid="delete-project-editor"><Trash2 /></Button>
        </div>
        <Timeline audio={audio.data} analysis={analysis.data} clips={clips.data ?? []} onClipChange={onClipChange}
          onSelect={(cid) => { useEditor.setState({ selectedId: cid }); if (cid) { const c = clips.data?.find((x) => x.id === cid); if (c) useEditor.setState({ inPoint: c.start, outPoint: c.end }); } }} />
      </section>
      <aside className="inspector glass refract">
        <div className="inspector-tabs">
          <Segmented<Tab> block label="Bereich" value={tab} onChange={setTab} options={[
            { value: "clips", label: <><Clapperboard />Clips{clips.data?.length ? ` (${clips.data.length})` : ""}</> },
            { value: "transcript", label: <><FileText />Text</> },
            { value: "upload", label: <><Send />Upload</> },
            { value: "export", label: <><Rocket />Export</> },
          ]} />
        </div>
        <div className="inspector-body">
          {tab === "clips" && (
            <ClipList note={analysis.data?.ai_note} project={p} clips={clips.data ?? []} analyzing={analyzing} onAnalyze={() => analyze.mutate()} onExplain={() => setTab("upload")}
              onCreate={() => createClip.mutate()}
              onRename={(cid, title) => api.updateClip(cid, { title }).then(invalidateClips).catch((e) => toast.error(e))}
              onDelete={(cid) => api.deleteClip(cid).then(() => { if (useEditor.getState().selectedId === cid) useEditor.setState({ selectedId: null }); invalidateClips(); }).catch((e) => toast.error(e))} />
          )}
          {tab === "transcript" && <TranscriptPanel project={p} />}
          {tab === "upload" && <UploadPanel clip={selected} />}
          {tab === "export" && <ExportPanel project={p} clip={selected} />}
        </div>
      </aside>
    </div>
  );
}
