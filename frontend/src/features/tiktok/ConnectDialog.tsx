import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AtSign, Copy, KeyRound, LogIn, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "../../components/toasts";
import { Button, Dialog, Field, Segmented, Switch } from "../../components/ui";
import { api } from "../../lib/api";
import { EMBEDDED } from "../../lib/embed";
import type { TikTokAccount } from "../../lib/types";

export function ConnectDialog({ open, onOpenChange, accounts }: { open: boolean; onOpenChange: (o: boolean) => void; accounts: TikTokAccount[] }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="TikTok-Konto verbinden">
      <ConnectForm accounts={accounts} onDone={() => onOpenChange(false)} />
    </Dialog>
  );
}

/** Inhalt des Dialogs; auch als eigene Seite für das Dashboard (ConnectPage). */
export function ConnectForm({ accounts, onDone, official = false, dashboard = official }: { accounts: TikTokAccount[]; onDone?: () => void; official?: boolean; /** nach der Anmeldung zurück auf die eigene Seite statt nach ClipForge */ dashboard?: boolean }) {
  const qc = useQueryClient();
  const [way, setWay] = useState<"public" | "api">(official ? "api" : "public");
  const [name, setName] = useState("");
  const [key, setKey] = useState("");
  const [secret, setSecret] = useState("");
  const [upload, setUpload] = useState(official);
  const login = useQuery({ queryKey: ["tiktok-login"], queryFn: api.tiktokLoginInfo, enabled: way === "api" });
  const reload = () => qc.invalidateQueries({ queryKey: ["tiktok"] });
  const add = useMutation({
    mutationFn: () => api.tiktokAdd(name),
    onSuccess: () => { setName(""); reload(); onDone?.(); toast.success("TikTok-Konto verbunden"); },
    onError: (e) => toast.error(e),
  });
  const remove = useMutation({ mutationFn: (id: string) => api.tiktokRemove(id), onSuccess: reload, onError: (e) => toast.error(e) });
  const start = useMutation({
    mutationFn: async () => {
      if (key.trim() && secret.trim()) await api.saveSettings({ tiktok_client_key: key.trim(), tiktok_client_secret: secret.trim() });
      return api.tiktokLogin(upload, dashboard);
    },
    onSuccess: (r) => {
      if (!EMBEDDED) return location.assign(r.url);
      // TikTok lässt sich nicht einbetten: Anmeldung in neuem Tab, die Zahlen laden bei der Rückkehr neu
      if (window.open(r.url, "_blank")) onDone?.();
      else toast.error(new Error("Der Browser hat das Anmeldefenster blockiert. Bitte Pop-ups für diese Seite erlauben."));
    },
    onError: (e) => toast.error(e),
  });
  const ready = !!login.data?.configured || (!!key.trim() && !!secret.trim());

  return (
    <>
      <Segmented block value={way} onChange={setWay} label="Verbindungsart" options={[{ value: "public", label: "Nutzername" }, { value: "api", label: "Offizielle Anmeldung" }]} />
      {way === "public" ? (
        <form className="col" style={{ gap: "var(--space-3)" }} onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
          <span className="muted" style={{ fontSize: "var(--text-sm)" }}>Liest dein öffentliches Profil, ohne Login. Das Profil darf nicht auf privat stehen.</span>
          <div className="row">
            <div className="field grow"><AtSign /><input value={name} onChange={(e) => setName(e.target.value)} placeholder="Nutzername oder Profil-Link" aria-label="TikTok-Nutzername" data-testid="tiktok-username" autoFocus /></div>
            <Button type="submit" variant="primary" disabled={!name.trim() || add.isPending}>{add.isPending ? "Liest Profil …" : "Verbinden"}</Button>
          </div>
        </form>
      ) : (
        <div className="col" style={{ gap: "var(--space-3)" }}>
          <ol className="muted tt-steps">
            <li>Auf <a href="https://developers.tiktok.com/apps" target="_blank" rel="noreferrer">developers.tiktok.com</a> eine App öffnen oder anlegen und oben auf „Sandbox“ schalten.</li>
            <li>„Login Kit“ für Desktop hinzufügen und die Rechte <code>{[...(login.data?.scopes ?? ["…"]), ...(upload && login.data ? [login.data.upload_scope] : [])].join(", ")}</code> aktivieren.{upload && " Dafür zusätzlich das Produkt „Content Posting API“ hinzufügen."}</li>
            <li>Diese Redirect URI eintragen:
              <span className="row" style={{ marginTop: 4 }}><code className="grow" style={{ userSelect: "all", overflowWrap: "anywhere" }}>{login.data?.redirect_uri ?? "…"}</code>
                <Button size="sm" icon variant="ghost" aria-label="Redirect URI kopieren" onClick={() => login.data && navigator.clipboard.writeText(login.data.redirect_uri).then(() => toast.success("Kopiert"))}><Copy /></Button></span></li>
            <li>Unter „Target users“ jedes TikTok-Konto hinzufügen, das du verbinden willst.</li>
          </ol>
          <Field label="Client Key"><div className="field"><KeyRound /><input value={key} onChange={(e) => setKey(e.target.value)} autoComplete="off" placeholder={login.data?.configured ? "Gespeichert" : ""} /></div></Field>
          <Field label="Client Secret"><div className="field"><KeyRound /><input type="password" value={secret} onChange={(e) => setSecret(e.target.value)} autoComplete="off" placeholder={login.data?.configured ? "Gespeichert" : ""} /></div></Field>
          <label className="row" style={{ fontSize: "var(--text-sm)" }}><Switch checked={upload} onChange={setUpload} label="Clips als Entwurf senden" />ClipForge darf Clips als Entwurf in mein TikTok-Postfach legen</label>
          <Button variant="primary" disabled={!ready || start.isPending} onClick={() => start.mutate()}><LogIn />Bei TikTok anmelden</Button>
        </div>
      )}
      {accounts.length > 0 && (
        <div className="opt-group">
          <span className="eyebrow">Verbunden</span>
          {accounts.map((a) => (
            <div key={a.id} className="row">
              <strong style={{ fontSize: "var(--text-sm)" }}>{a.username ? `@${a.username}` : a.display_name}</strong>
              <span className="badge">{a.source === "api" ? (a.can_upload ? "Offiziell, mit Entwürfen" : "Offiziell angemeldet") : "Öffentliches Profil"}</span>
              <span className="spacer" />
              <Button size="sm" icon variant="ghost" aria-label="Konto trennen" disabled={remove.isPending}
                onClick={() => window.confirm("Konto trennen? Der gespeicherte Verlauf wird gelöscht.") && remove.mutate(a.id)}><Trash2 /></Button>
            </div>
          ))}
        </div>
      )}
    </>
  );
}
