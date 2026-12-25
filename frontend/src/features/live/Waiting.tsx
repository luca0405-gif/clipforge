import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Clock, Rocket, SlidersHorizontal, Undo2, Volume2, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { toast } from "../../components/toasts";
import { Button, Slider } from "../../components/ui";
import { volumeLabel } from "../../components/Volume";
import { useMotion } from "../../design/motion";
import { api } from "../../lib/api";
import { fmtRelative, fmtTime } from "../../lib/format";
import type { WaitingClip } from "../../lib/types";

/** Lautstärke im fertigen Video, gespeichert beim Loslassen. */
function ClipVolume({ clip, onSaved }: { clip: WaitingClip; onSaved: () => void }) {
  const saved = clip.settings.volume ?? 1;
  const [value, setValue] = useState(saved);
  useEffect(() => setValue(saved), [saved]);
  const save = useMutation({
    mutationFn: (volume: number) => api.updateClip(clip.id, { settings: { ...clip.settings, volume } }),
    onSuccess: onSaved,
    onError: (e: Error) => { setValue(saved); toast.error(e); },
  });
  return (
    <div className="clip-volume" title="Lautstärke im fertigen Video">
      <Volume2 size={14} />
      <Slider value={value} max={2} step={0.05} onChange={setValue} onCommit={(v) => save.mutate(v)} label={`Lautstärke von ${clip.settings.headline || clip.title}`} />
      <span className="tnum">{volumeLabel(value)}</span>
    </div>
  );
}

/** Automatisch geholte Clips: erst Einstellungen ansehen oder ändern, dann erstellen. */
export function Waiting() {
  const qc = useQueryClient();
  const nav = useNavigate();
  const m = useMotion();
  const q = useQuery({ queryKey: ["waiting"], queryFn: api.waiting, refetchInterval: 10000 });
  const removed = useQuery({ queryKey: ["waiting", "removed"], queryFn: api.removedWaiting, refetchInterval: 30000 });
  const [open, setOpen] = useState(false);
  const back = useMutation({ mutationFn: (id: string) => api.updateClip(id, { waiting: true }), onSuccess: () => refresh(), onError: (e: Error) => toast.error(e) });
  const styles = useQuery({ queryKey: ["caption-styles"], queryFn: api.captionStyles, staleTime: Infinity });
  const refresh = () => { void qc.invalidateQueries({ queryKey: ["waiting"] }); void qc.invalidateQueries({ queryKey: ["projects"] }); void qc.invalidateQueries({ queryKey: ["exports"] }); };
  const run = useMutation({
    mutationFn: (ids?: string[]) => api.exportWaiting(ids),
    onSuccess: (r) => { toast.info(r.length === 1 ? "Clip wird erstellt" : `${r.length} Clips werden erstellt`, "Danach liegen sie in der Bibliothek."); refresh(); },
    onError: (e: Error) => toast.error(e),
  });
  const skip = useMutation({ mutationFn: (id: string) => api.updateClip(id, { waiting: false }), onSuccess: refresh, onError: (e: Error) => toast.error(e) });
  const rows = q.data ?? [];
  const out = removed.data ?? [];
  if (!rows.length && !out.length) return null;
  const label = (id?: string) => (!id || id === "none" ? "ohne Untertitel" : `Untertitel ${styles.data?.styles.find((s) => s.id === id)?.label ?? id}`);
  return (
    <motion.section className="card glass refract col" style={{ gap: "var(--space-3)" }} {...m.list} data-testid="waiting">
      <div className="row" style={{ flexWrap: "wrap" }}>
        <Clock size={18} style={{ color: "var(--accent)" }} /><h2 className="grow">{rows.length ? "Neue Clips warten auf dich" : "Gerade wartet kein Clip"}</h2>
        {rows.length > 0 && <Button variant="primary" onClick={() => run.mutate(undefined)} disabled={run.isPending}><Rocket />{rows.length === 1 ? "Clip erstellen" : `Alle ${rows.length} erstellen`}</Button>}
      </div>
      <p className="muted" style={{ margin: 0, fontSize: "var(--text-sm)" }}>Erstellt wird erst, wenn du es startest. Unter „Einstellungen“ änderst du Überschrift, Untertitel und Format und kannst sie dort für alle wartenden Clips übernehmen.</p>
      <AnimatePresence initial={false}>
        {rows.map((c) => (
          <motion.div key={c.id} layout className="draft-row" {...m.list} data-testid="waiting-clip">
            {c.thumb_url ? <img src={c.thumb_url} alt="" loading="lazy" referrerPolicy="no-referrer" style={{ width: 96, height: 54 }} /> : <span className="draft-thumb" />}
            <div className="col grow" style={{ gap: 4, minWidth: 0 }}>
              <strong className="draft-title">{c.settings.headline || c.title}</strong>
              <span className="subtle" style={{ fontSize: "var(--text-xs)" }}>{c.channel}{c.clip_created_at && ` · ${fmtRelative(c.clip_created_at)}`} · {fmtTime(c.duration)} · {c.settings.aspect} · {label(c.settings.captions)}</span>
              {c.reasons.length > 0 && <span className="muted" style={{ fontSize: "var(--text-xs)" }}>{c.reasons.join(" · ")}</span>}
              <ClipVolume clip={c} onSaved={refresh} />
            </div>
            <div className="row">
              <Button size="sm" onClick={() => nav(c.path)}><SlidersHorizontal />Einstellungen</Button>
              <Button size="sm" onClick={() => run.mutate([c.id])} disabled={run.isPending}><Rocket />Erstellen</Button>
              <Button size="sm" icon variant="ghost" aria-label="Aussortieren" title="Aussortieren" onClick={() => skip.mutate(c.id)} disabled={skip.isPending}><X /></Button>
            </div>
          </motion.div>
        ))}
      </AnimatePresence>
      {out.length > 0 && (
        <div className="col" style={{ gap: "var(--space-2)" }} data-testid="removed-clips">
          <Button size="sm" variant="ghost" aria-expanded={open} onClick={() => setOpen(!open)} style={{ alignSelf: "flex-start" }}>Aussortiert ({out.length}) {open ? "ausblenden" : "anzeigen"}</Button>
          {open && out.map((c) => (
            <div key={c.id} className="row" style={{ fontSize: "var(--text-sm)" }}>
              <span className="grow muted">{c.settings.headline || c.title} · {c.channel}</span>
              <Button size="sm" onClick={() => back.mutate(c.id)} disabled={back.isPending}><Undo2 />Zurückholen</Button>
            </div>
          ))}
        </div>
      )}
    </motion.section>
  );
}
