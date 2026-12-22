import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Radio, Scissors, Square } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { toast } from "../../components/toasts";
import { Button, ErrorBox, Field, Progress, Slider } from "../../components/ui";
import { useMotion } from "../../design/motion";
import { api, ApiError } from "../../lib/api";
import { fmtTime } from "../../lib/format";
import { AutoWatch } from "./AutoWatch";
import { Drafts } from "./Drafts";
import { Waiting } from "./Waiting";

export function LivePage() {
  const qc = useQueryClient();
  const nav = useNavigate();
  const m = useMotion();
  const [url, setUrl] = useState("");
  const [buffer, setBuffer] = useState(10);
  const sessions = useQuery({ queryKey: ["live"], queryFn: api.live, refetchInterval: 2000 });
  const start = useMutation({ mutationFn: () => api.liveStart(url, buffer), onSuccess: () => { setUrl(""); qc.invalidateQueries({ queryKey: ["live"] }); } });
  const clip = useMutation({
    mutationFn: ({ id, s }: { id: string; s: number }) => api.liveClip(id, s),
    onSuccess: (p) => { toast.success("Live-Clip gesichert", "Wird importiert und analysiert."); nav(`/p/${p.id}`); },
    onError: (e) => toast.error(e),
  });
  const stop = useMutation({ mutationFn: (id: string) => api.liveStop(id), onSuccess: () => qc.invalidateQueries({ queryKey: ["live"] }) });

  return (
    <div className="page-inner">
      <Waiting />
      <Drafts />
      <AutoWatch />
      <motion.section className="card glass refract col" style={{ gap: "var(--space-4)" }} {...m.list}>
        <div className="row"><Radio size={18} style={{ color: "var(--danger)" }} /><h2>Live-Clipping</h2></div>
        <p className="muted" style={{ margin: 0, fontSize: "var(--text-sm)" }}>ClipForge puffert einen laufenden Stream verlustfrei. Mit einem Klick sicherst du die letzten Sekunden als Projekt und schneidest es danach wie jedes andere Video.</p>
        <form className="row" style={{ gap: "var(--space-3)", flexWrap: "wrap", alignItems: "flex-end" }} onSubmit={(e) => { e.preventDefault(); if (url) start.mutate(); }}>
          <div className="grow" style={{ minWidth: 280 }}><Field label="Kanal oder Stream-Link"><div className="field"><input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="twitch.tv/kanal  ·  youtube.com/watch?v=… (live)" /></div></Field></div>
          <div style={{ width: 220 }}><Field label={`Puffer: ${buffer} Min.`}><Slider value={buffer} min={1} max={60} step={1} onChange={setBuffer} label="Puffer" /></Field></div>
          <Button variant="primary" type="submit" disabled={!url || start.isPending}><Radio />{start.isPending ? "Verbindet …" : "Puffern starten"}</Button>
        </form>
        {start.error && <ErrorBox error={start.error instanceof ApiError ? start.error : { message: String(start.error) }} />}
      </motion.section>

      <AnimatePresence>
        {(sessions.data ?? []).map((s) => (
          <motion.section key={s.id} layout className="card glass refract col" {...m.list}>
            <div className="row">
              <span className="badge danger"><span className={`dot${s.running ? " pulse" : ""}`} />{s.running ? "LIVE" : "Beendet"}</span>
              <strong>{s.channel}</strong><span className="subtle" style={{ fontSize: "var(--text-xs)" }}>{s.platform}</span>
              <span className="spacer" />
              <Button size="sm" variant="danger" onClick={() => stop.mutate(s.id)}><Square />Stoppen</Button>
            </div>
            <Progress value={Math.min(1, s.buffered_seconds / (s.buffer_minutes * 60))} />
            <span className="subtle tnum" style={{ fontSize: "var(--text-xs)" }}>Gepuffert: {fmtTime(s.buffered_seconds)} von {s.buffer_minutes}:00</span>
            {s.error && <ErrorBox error={{ message: "Stream-Aufnahme gestoppt", hint: s.error }} />}
            <div className="row" style={{ flexWrap: "wrap" }}>
              {[30, 60, 120, 300].map((sec) => (
                <Button key={sec} onClick={() => clip.mutate({ id: s.id, s: sec })} disabled={clip.isPending || s.buffered_seconds < 4}><Scissors />Letzte {sec < 60 ? `${sec} s` : `${sec / 60} Min.`}</Button>
              ))}
            </div>
          </motion.section>
        ))}
      </AnimatePresence>
    </div>
  );
}
