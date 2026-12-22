import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, PlayCircle, RefreshCw, Send, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useNavigate } from "react-router";
import { toast } from "../../components/toasts";
import { Button } from "../../components/ui";
import { useMotion } from "../../design/motion";
import { api } from "../../lib/api";
import { fmtRelative } from "../../lib/format";
import type { TikTokDraft } from "../../lib/types";

const STATUS: Record<TikTokDraft["status"], { label: string; tone: string }> = {
  waiting: { label: "Wartet", tone: "" },
  processing: { label: "Wird übertragen", tone: "accent" },
  inbox: { label: "Im TikTok-Postfach", tone: "accent" },
  posted: { label: "Gepostet", tone: "success" },
  error: { label: "Fehler", tone: "danger" },
  expired: { label: "Abgelaufen", tone: "" },
  discarded: { label: "Verworfen", tone: "" },
};

function DraftRow({ d }: { d: TikTokDraft }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const m = useMotion();
  const done = { onSuccess: () => qc.invalidateQueries({ queryKey: ["tiktok-drafts"] }), onError: (e: Error) => toast.error(e) };
  const retry = useMutation({ mutationFn: () => api.retryDraft(d.id), ...done });
  const discard = useMutation({ mutationFn: () => api.discardDraft(d.id), ...done });
  const st = STATUS[d.status];
  const again = d.status === "error" || d.status === "expired";
  return (
    <motion.div layout className="draft-row" {...m.list} data-testid="tiktok-draft">
      {d.has_file ? <img src={api.exportThumb(d.export_id)} alt="" loading="lazy" /> : <span className="draft-thumb" />}
      <div className="col grow" style={{ gap: 4, minWidth: 0 }}>
        <strong className="draft-title">{d.title}</strong>
        <span className="subtle" style={{ fontSize: "var(--text-xs)" }}>{d.channel} · Clip von {fmtRelative(d.clip_created_at)}{d.account && ` · @${d.account}`}</span>
        {d.error && <span style={{ fontSize: "var(--text-xs)", color: d.status === "error" ? "var(--danger)" : "var(--fg-subtle)" }}>{d.error}</span>}
      </div>
      <span className={`badge ${st.tone}`}>{st.label}</span>
      <div className="row">
        <Button size="sm" onClick={() => navigator.clipboard.writeText(d.text).then(() => toast.success("Text kopiert", "In TikTok bei der Beschreibung einfügen."))}><Copy />Text</Button>
        {again && <Button size="sm" onClick={() => retry.mutate()} disabled={retry.isPending}><RefreshCw />Erneut</Button>}
        <Button size="sm" icon variant="ghost" aria-label="Clip öffnen" onClick={() => nav(`/p/${d.project_id}`)}><PlayCircle /></Button>
        {(again || d.status === "waiting") && <Button size="sm" icon variant="ghost" aria-label="Nicht senden" onClick={() => discard.mutate()} disabled={discard.isPending}><X /></Button>}
      </div>
    </motion.div>
  );
}

export function Drafts() {
  const m = useMotion();
  const q = useQuery({ queryKey: ["tiktok-drafts"], queryFn: api.tiktokDrafts, refetchInterval: 15000 });
  const rows = (q.data ?? []).filter((d) => d.status !== "discarded");
  if (!rows.length) return null;
  return (
    <motion.section className="card glass refract col" style={{ gap: "var(--space-3)" }} {...m.list}>
      <div className="row"><Send size={18} style={{ color: "var(--accent)" }} /><h2>TikTok-Entwürfe</h2></div>
      <p className="muted" style={{ margin: 0, fontSize: "var(--text-sm)" }}>Öffne in der TikTok-App die Benachrichtigung im Postfach, füge den Text ein und poste. TikTok nimmt höchstens 5 offene Entwürfe in 24 Stunden an, weitere Clips warten hier.</p>
      <AnimatePresence initial={false}>{rows.map((d) => <DraftRow key={d.id} d={d} />)}</AnimatePresence>
    </motion.section>
  );
}
