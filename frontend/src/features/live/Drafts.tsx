import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, PlayCircle, RefreshCw, Send, Smartphone, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useNavigate } from "react-router";
import { toast } from "../../components/toasts";
import { Button, Switch } from "../../components/ui";
import { useMotion } from "../../design/motion";
import { api } from "../../lib/api";
import { fmtRelative } from "../../lib/format";
import type { TikTokDraft } from "../../lib/types";

export const STATUS: Record<TikTokDraft["status"], { label: string; tone: string }> = {
  waiting: { label: "Wartet", tone: "" },
  processing: { label: "Wird übertragen", tone: "accent" },
  inbox: { label: "Im TikTok-Postfach", tone: "accent" },
  posted: { label: "Gepostet", tone: "success" },
  error: { label: "Fehler", tone: "danger" },
  expired: { label: "Abgelaufen", tone: "" },
  discarded: { label: "Verworfen", tone: "" },
};

function DraftRow({ d, phone }: { d: TikTokDraft; phone: boolean }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const m = useMotion();
  const done = { onSuccess: () => qc.invalidateQueries({ queryKey: ["tiktok-drafts"] }), onError: (e: Error) => toast.error(e) };
  const retry = useMutation({ mutationFn: () => api.retryDraft(d.id), ...done });
  const discard = useMutation({ mutationFn: () => api.discardDraft(d.id), ...done });
  const send = useMutation({ mutationFn: () => api.draftToPhone(d.id), onSuccess: () => { toast.success("Text ist auf dem Handy"); void qc.invalidateQueries({ queryKey: ["tiktok-drafts"] }); }, onError: (e: Error) => toast.error(e) });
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
        {phone && <Button size="sm" onClick={() => send.mutate()} disabled={send.isPending}><Smartphone />Handy</Button>}
        {again && <Button size="sm" onClick={() => retry.mutate()} disabled={retry.isPending}><RefreshCw />Erneut</Button>}
        <Button size="sm" icon variant="ghost" aria-label="Clip öffnen" onClick={() => nav(`/p/${d.project_id}`)}><PlayCircle /></Button>
        {(again || d.status === "waiting") && <Button size="sm" icon variant="ghost" aria-label="Nicht senden" onClick={() => discard.mutate()} disabled={discard.isPending}><X /></Button>}
      </div>
    </motion.div>
  );
}

function Phone() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["phone"], queryFn: api.phone });
  const set = useMutation({
    mutationFn: api.setPhone,
    onSuccess: (d) => { qc.setQueryData(["phone"], d); void qc.invalidateQueries({ queryKey: ["settings"] }); },
    onError: (e: Error) => toast.error(e),
  });
  const test = useMutation({ mutationFn: api.testPhone, onSuccess: () => toast.success("Test gesendet", "Schau aufs Handy."), onError: (e: Error) => toast.error(e) });
  if (!q.data) return null;
  const p = q.data;
  return (
    <div className="col" style={{ gap: "var(--space-3)" }} data-testid="phone-setup">
      <label className="row" style={{ fontSize: "var(--text-sm)" }}>
        <Switch checked={p.enabled} onChange={(on) => set.mutate(on)} label="Text aufs Handy schicken" />
        Text mit Hashtags aufs Handy schicken, sobald der Clip im TikTok-Postfach liegt
      </label>
      {p.enabled && (
        <div className="row" style={{ gap: "var(--space-4)", flexWrap: "wrap" }}>
          <img src={p.qr} alt="QR-Code zum Abonnieren in der ntfy-App" width={148} height={148} style={{ borderRadius: "var(--radius-sm)" }} />
          <div className="col grow" style={{ gap: "var(--space-2)", minWidth: 240, fontSize: "var(--text-sm)" }}>
            <span>1. Auf dem Android-Handy die kostenlose App „ntfy“ installieren (ab Version 1.23, ohne Konto).</span>
            <span>2. QR-Code mit der Kamera scannen. Klappt das nicht: in ntfy auf „+“ tippen und dieses Thema eintragen:</span>
            <code className="mono" style={{ fontSize: "var(--text-xs)", userSelect: "all", overflowWrap: "anywhere" }}>{p.topic}</code>
            <span className="subtle" style={{ fontSize: "var(--text-xs)" }}>Der Text läuft über {p.server.replace(/^https?:\/\//, "")}. Wer das Thema kennt, kann mitlesen, also nicht weitergeben.</span>
            <div className="row"><Button size="sm" onClick={() => test.mutate()} disabled={test.isPending}><Smartphone />Test senden</Button></div>
          </div>
        </div>
      )}
    </div>
  );
}

export function Drafts() {
  const m = useMotion();
  const q = useQuery({ queryKey: ["tiktok-drafts"], queryFn: api.tiktokDrafts, refetchInterval: 15000 });
  const phone = useQuery({ queryKey: ["phone"], queryFn: api.phone }).data?.enabled ?? false;
  const rows = (q.data ?? []).filter((d) => d.status !== "discarded");
  return (
    <motion.section className="card glass refract col" style={{ gap: "var(--space-3)" }} {...m.list}>
      <div className="row"><Send size={18} style={{ color: "var(--accent)" }} /><h2>TikTok-Entwürfe</h2></div>
      <p className="muted" style={{ margin: 0, fontSize: "var(--text-sm)" }}>Öffne in der TikTok-App die Benachrichtigung im Postfach, füge den Text ein und poste. TikTok nimmt höchstens 5 offene Entwürfe in 24 Stunden an, weitere Clips warten hier.</p>
      <Phone />
      <AnimatePresence initial={false}>{rows.map((d) => <DraftRow key={d.id} d={d} phone={phone} />)}</AnimatePresence>
    </motion.section>
  );
}
