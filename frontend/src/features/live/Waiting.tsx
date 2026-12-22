import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Clock, Rocket, SlidersHorizontal, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useNavigate } from "react-router";
import { toast } from "../../components/toasts";
import { Button } from "../../components/ui";
import { useMotion } from "../../design/motion";
import { api } from "../../lib/api";
import { fmtRelative, fmtTime } from "../../lib/format";

/** Automatisch geholte Clips: erst Einstellungen ansehen oder ändern, dann erstellen. */
export function Waiting() {
  const qc = useQueryClient();
  const nav = useNavigate();
  const m = useMotion();
  const q = useQuery({ queryKey: ["waiting"], queryFn: api.waiting, refetchInterval: 10000 });
  const styles = useQuery({ queryKey: ["caption-styles"], queryFn: api.captionStyles, staleTime: Infinity });
  const refresh = () => { void qc.invalidateQueries({ queryKey: ["waiting"] }); void qc.invalidateQueries({ queryKey: ["exports"] }); };
  const run = useMutation({
    mutationFn: (ids?: string[]) => api.exportWaiting(ids),
    onSuccess: (r) => { toast.info(r.length === 1 ? "Clip wird erstellt" : `${r.length} Clips werden erstellt`, "Danach liegen sie in der Bibliothek."); refresh(); },
    onError: (e: Error) => toast.error(e),
  });
  const skip = useMutation({ mutationFn: (id: string) => api.updateClip(id, { waiting: false }), onSuccess: refresh, onError: (e: Error) => toast.error(e) });
  const rows = q.data ?? [];
  if (!rows.length) return null;
  const label = (id?: string) => (!id || id === "none" ? "ohne Untertitel" : `Untertitel ${styles.data?.styles.find((s) => s.id === id)?.label ?? id}`);
  return (
    <motion.section className="card glass refract col" style={{ gap: "var(--space-3)" }} {...m.list} data-testid="waiting">
      <div className="row" style={{ flexWrap: "wrap" }}>
        <Clock size={18} style={{ color: "var(--accent)" }} /><h2 className="grow">Neue Clips warten auf dich</h2>
        <Button variant="primary" onClick={() => run.mutate(undefined)} disabled={run.isPending}><Rocket />{rows.length === 1 ? "Clip erstellen" : `Alle ${rows.length} erstellen`}</Button>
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
            </div>
            <div className="row">
              <Button size="sm" onClick={() => nav(c.path)}><SlidersHorizontal />Einstellungen</Button>
              <Button size="sm" onClick={() => run.mutate([c.id])} disabled={run.isPending}><Rocket />Erstellen</Button>
              <Button size="sm" icon variant="ghost" aria-label="Nicht erstellen" title="Nicht erstellen" onClick={() => skip.mutate(c.id)} disabled={skip.isPending}><X /></Button>
            </div>
          </motion.div>
        ))}
      </AnimatePresence>
    </motion.section>
  );
}
