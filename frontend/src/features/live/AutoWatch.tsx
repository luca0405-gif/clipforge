import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, PlayCircle, RefreshCw, Trash2, Tv } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { toast } from "../../components/toasts";
import { Button, ErrorBox, Field, Segmented, Slider, Switch } from "../../components/ui";
import { useMotion } from "../../design/motion";
import { api, ApiError } from "../../lib/api";
import { fmtRelative } from "../../lib/format";
import type { ExportSettings, Watch } from "../../lib/types";
import { DEFAULT_EXPORT } from "../editor/store";

const STATUS: Record<Watch["status"], string> = {
  idle: "Offline – wartet auf Stream", live: "Live", waiting_vod: "Stream beendet – wartet auf VOD",
  processing: "Verarbeitet", error: "Fehler",
};

function WatchCard({ w }: { w: Watch }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const m = useMotion();
  const upd = (data: Partial<Watch>) => api.updateWatch(w.id, data).then(() => qc.invalidateQueries({ queryKey: ["watches"] })).catch((e) => toast.error(e));
  const check = useMutation({ mutationFn: () => api.checkWatch(w.id), onSuccess: () => qc.invalidateQueries({ queryKey: ["watches"] }), onError: (e) => toast.error(e) });
  const latest = useMutation({
    mutationFn: () => api.processLatest(w.id),
    onSuccess: (r) => { toast.success("VOD wird verarbeitet", r.vod.title || r.vod.id); qc.invalidateQueries({ queryKey: ["watches"] }); },
    onError: (e) => toast.error(e),
  });
  const del = useMutation({ mutationFn: () => api.deleteWatch(w.id), onSuccess: () => qc.invalidateQueries({ queryKey: ["watches"] }) });
  return (
    <motion.div layout className="watch-card glass refract" {...m.list} data-testid="watch-card">
      <div className="row">
        {w.is_live ? <span className="badge danger"><span className="live-dot" />LIVE</span> : <Tv size={16} className="subtle" />}
        <strong>{w.channel}</strong>
        <span className="subtle grow" style={{ fontSize: "var(--text-xs)" }}>{w.is_live && w.live_title ? w.live_title : STATUS[w.status]}</span>
        <Switch checked={w.enabled} onChange={(enabled) => upd({ enabled })} label="Beobachten" />
      </div>
      <div className="row" style={{ flexWrap: "wrap", gap: "var(--space-4)", fontSize: "var(--text-sm)" }}>
        <label className="row"><Switch checked={w.auto_export} onChange={(auto_export) => upd({ auto_export })} label="Auto-Export" />Beste Clips automatisch exportieren</label>
        {w.auto_export && <span className="muted">Top {w.top_n} ab Score {Math.round(w.min_virality)}</span>}
      </div>
      {w.error && <ErrorBox error={{ message: w.error }} />}
      <div className="row" style={{ flexWrap: "wrap" }}>
        <span className="subtle" style={{ fontSize: "var(--text-2xs)" }}>{w.last_checked_at ? `Geprüft ${fmtRelative(w.last_checked_at)}` : "Noch nicht geprüft"}</span>
        <span className="spacer" />
        {w.last_project_id && <Button size="sm" variant="ghost" onClick={() => nav(`/p/${w.last_project_id}`)}><PlayCircle />Letztes VOD</Button>}
        <Button size="sm" onClick={() => latest.mutate()} disabled={latest.isPending} title="Neuestes VOD jetzt analysieren und clippen">{latest.isPending ? "Sucht …" : "Neuestes VOD clippen"}</Button>
        <Button size="sm" icon variant="ghost" aria-label="Jetzt prüfen" onClick={() => check.mutate()} disabled={check.isPending}><RefreshCw /></Button>
        <Button size="sm" icon variant="ghost" aria-label="Kanal entfernen" onClick={() => del.mutate()}><Trash2 /></Button>
      </div>
    </motion.div>
  );
}

export function AutoWatch() {
  const qc = useQueryClient();
  const m = useMotion();
  const [channel, setChannel] = useState("");
  const [topN, setTopN] = useState(3);
  const [minV, setMinV] = useState(55);
  const [autoExport, setAutoExport] = useState(true);
  const [aspect, setAspect] = useState<ExportSettings["aspect"]>("9:16");
  const watches = useQuery({ queryKey: ["watches"], queryFn: api.watches, refetchInterval: 10000 });
  const add = useMutation({
    mutationFn: () => api.addWatch({ channel, auto_export: autoExport, top_n: topN, min_virality: minV,
      export_settings: { ...DEFAULT_EXPORT, aspect, layout: aspect === "16:9" ? "fit" : "track" } }),
    onSuccess: (w) => { setChannel(""); toast.success(`${w.channel} wird beobachtet`, "Nach jedem Stream werden die viralsten Momente geclippt."); qc.invalidateQueries({ queryKey: ["watches"] }); },
  });
  return (
    <motion.section className="card glass refract col" style={{ gap: "var(--space-4)" }} {...m.list}>
      <div className="row"><Eye size={18} style={{ color: "var(--accent)" }} /><h2>Auto-Watch</h2></div>
      <p className="muted" style={{ margin: 0, fontSize: "var(--text-sm)" }}>
        ClipForge beobachtet Twitch-Kanäle. Endet ein Stream, wird das VOD automatisch geladen, mit Chat, Audio und Transkript analysiert und die viralsten Clips mit Titel, Beschreibung und Hashtags exportiert.
      </p>
      <form className="row" style={{ gap: "var(--space-3)", flexWrap: "wrap", alignItems: "flex-end" }} onSubmit={(e) => { e.preventDefault(); if (channel) add.mutate(); }}>
        <div className="grow" style={{ minWidth: 220 }}><Field label="Twitch-Kanal"><div className="field"><input value={channel} onChange={(e) => setChannel(e.target.value)} placeholder="kanalname oder twitch.tv/kanalname" data-testid="watch-channel" /></div></Field></div>
        <div style={{ width: 150 }}><Field label={`Top ${topN} Clips`}><Slider value={topN} min={1} max={10} step={1} onChange={setTopN} label="Anzahl Clips" /></Field></div>
        <div style={{ width: 170 }}><Field label={`Ab Score ${minV}`}><Slider value={minV} min={0} max={95} step={5} onChange={setMinV} label="Mindest-Score" /></Field></div>
        <Segmented value={aspect} onChange={setAspect} label="Format" options={[{ value: "9:16", label: "9:16" }, { value: "1:1", label: "1:1" }, { value: "16:9", label: "16:9" }]} />
        <label className="row" style={{ fontSize: "var(--text-sm)" }}><Switch checked={autoExport} onChange={setAutoExport} label="Auto-Export" />Auto-Export</label>
        <Button variant="primary" type="submit" disabled={!channel || add.isPending}><Eye />Beobachten</Button>
      </form>
      {add.error && <ErrorBox error={add.error instanceof ApiError ? add.error : { message: String(add.error) }} />}
      <AnimatePresence>{(watches.data ?? []).map((w) => <WatchCard key={w.id} w={w} />)}</AnimatePresence>
    </motion.section>
  );
}
