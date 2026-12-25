import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Send } from "lucide-react";
import { useState } from "react";
import { toast } from "../../components/toasts";
import { Button, Dialog } from "../../components/ui";
import { api } from "../../lib/api";
import { EMBEDDED } from "../../lib/embed";
import type { Export, TikTokAccount, TikTokDraft } from "../../lib/types";
import { STATUS } from "../live/Drafts";
import { ConnectForm } from "../tiktok/ConnectDialog";

/** Alle TikTok-Entwürfe; solange einer unterwegs ist, wird der Stand öfter geholt. */
export const useDrafts = () => useQuery({
  queryKey: ["tiktok-drafts", "all"], queryFn: api.tiktokDraftsAll,
  refetchInterval: (q) => (q.state.data?.some((d) => d.status === "waiting" || d.status === "processing") ? 5_000 : 30_000),
});

export const draftsOf = (all: TikTokDraft[] | undefined, exportId: string) => (all ?? []).filter((d) => d.export_id === exportId && d.status !== "discarded");

/** Beschriftung des Knopfs: der Stand des letzten Entwurfs, sonst „Hochladen“. */
export function uploadLabel(drafts: TikTokDraft[]) {
  const d = drafts[0];
  if (!d) return "Hochladen";
  return d.status === "error" || d.status === "expired" ? "Erneut hochladen" : STATUS[d.status].label;
}

const nameOf = (a: TikTokAccount) => (a.username ? `@${a.username}` : a.display_name);

function AccountRow({ ex, account, draft }: { ex: Export; account: TikTokAccount; draft: TikTokDraft | undefined }) {
  const qc = useQueryClient();
  const send = useMutation({
    mutationFn: () => api.addDraft(ex.id, account.id),
    onError: (e) => toast.error(e),
    onSettled: () => qc.invalidateQueries({ queryKey: ["tiktok-drafts"] }),
  });
  const there = draft?.status === "processing" || draft?.status === "inbox";
  const label = send.isPending ? "Überträgt …" : !draft ? "Hochladen" : draft.status === "waiting" ? "Jetzt versuchen" : "Erneut hochladen";
  return (
    <div className="opt-group" data-testid="upload-account">
      <div className="row">
        <strong className="grow" style={{ fontSize: "var(--text-sm)" }}>{nameOf(account)}</strong>
        {draft && !send.isPending && <span className={`badge ${STATUS[draft.status].tone}`}>{STATUS[draft.status].label}</span>}
        {!there && <Button size="sm" variant="primary" onClick={() => send.mutate()} disabled={send.isPending}><Send />{label}</Button>}
      </div>
      {draft?.error && !send.isPending && <span style={{ fontSize: "var(--text-xs)", color: draft.status === "error" ? "var(--danger)" : "var(--fg-subtle)" }}>{draft.error}</span>}
      {draft?.status === "inbox" && <span className="muted" style={{ fontSize: "var(--text-sm)" }}>Öffne in der TikTok-App die Benachrichtigung im Postfach, füge den Text ein und poste.</span>}
      {draft && <div className="row"><Button size="sm" onClick={() => navigator.clipboard.writeText(draft.text).then(() => toast.success("Text kopiert", "In TikTok bei der Beschreibung einfügen."))}><Copy />Text mit Hashtags kopieren</Button></div>}
    </div>
  );
}

function UploadBody({ ex }: { ex: Export }) {
  const drafts = draftsOf(useDrafts().data, ex.id);
  // Die Anmeldung läuft im Dashboard in einem anderen Tab: das neue Konto erscheint hier von selbst
  const q = useQuery({ queryKey: ["tiktok", "overview", "", 7], queryFn: () => api.tiktokOverview("", 7), refetchInterval: 5_000 });
  const [connect, setConnect] = useState(false);
  if (q.isError) return <div className="error-box" role="alert">{q.error.message}</div>;
  if (!q.data) return <span className="subtle">Lädt …</span>;
  const ready = q.data.accounts.filter((a) => a.can_upload);
  if (!ready.length || connect) {
    return (
      <>
        <p className="muted" style={{ margin: 0, fontSize: "var(--text-sm)" }}>{ready.length
          ? "Melde das weitere Konto bei TikTok an."
          : "Zum Hochladen muss TikTok einmal zustimmen. Melde dazu das Konto offiziell an, danach erscheint es hier."}</p>
        <ConnectForm accounts={q.data.accounts} official dashboard={EMBEDDED} />
        {ready.length > 0 && <Button onClick={() => setConnect(false)}>Zurück zum Hochladen</Button>}
      </>
    );
  }
  return (
    <>
      <p className="muted" style={{ margin: 0, fontSize: "var(--text-sm)" }}>Das Video kommt als Entwurf in dein TikTok-Postfach. Öffentlich wird es erst, wenn du es dort postest.</p>
      {ready.map((a) => <AccountRow key={a.id} ex={ex} account={a} draft={drafts.find((d) => d.account_id === a.id)} />)}
      <div className="row"><Button size="sm" variant="ghost" onClick={() => setConnect(true)}>Weiteres Konto verbinden</Button></div>
    </>
  );
}

export function UploadDialog({ ex, onClose }: { ex: Export | null; onClose: () => void }) {
  return (
    <Dialog open={!!ex} onOpenChange={(o) => !o && onClose()} title="Auf TikTok hochladen">
      {ex && <><strong style={{ fontSize: "var(--text-sm)" }}>{ex.title}</strong><UploadBody key={ex.id} ex={ex} /></>}
    </Dialog>
  );
}
