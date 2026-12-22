import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowDown, ChartColumn, ExternalLink, Pencil, Plus, RefreshCw } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { toast, useToasts } from "../../components/toasts";
import { Button, Dialog, Segmented, Tip } from "../../components/ui";
import { api } from "../../lib/api";
import { fmtCount, fmtDay, fmtRelative, fmtTime } from "../../lib/format";
import type { TikTokVideo } from "../../lib/types";
import { DailyChart, HistoryChart } from "./charts";
import { ConnectDialog } from "./ConnectDialog";

const num = (n: number | null | undefined) => (n == null ? "–" : fmtCount(n));
const gain = (n: number | null | undefined) => (n == null ? "–" : `+${fmtCount(n)}`);
const pct = (n: number | null | undefined) => (n == null ? "–" : `${n.toLocaleString("de-DE", { maximumFractionDigits: 1 })} %`);
const factor = (n: number | null) => (n == null ? "–" : `${n.toLocaleString("de-DE", { maximumFractionDigits: 1 })}×`);

type SortKey = "posted_at" | "views" | "views_24h" | "views_7d" | "likes" | "comments" | "shares" | "saves" | "engagement" | "vs_median";
const COLS: { key: SortKey; label: string; hint?: string; show: (v: TikTokVideo) => string }[] = [
  { key: "views", label: "Aufrufe", show: (v) => num(v.views) },
  { key: "views_24h", label: "24 Std.", hint: "Neue Aufrufe in den letzten 24 Stunden", show: (v) => gain(v.views_24h) },
  { key: "views_7d", label: "7 Tage", hint: "Neue Aufrufe in den letzten 7 Tagen", show: (v) => gain(v.views_7d) },
  { key: "likes", label: "Likes", show: (v) => num(v.likes) },
  { key: "comments", label: "Komm.", hint: "Kommentare", show: (v) => num(v.comments) },
  { key: "shares", label: "Geteilt", show: (v) => num(v.shares) },
  { key: "saves", label: "Gespeichert", hint: "Nur über das öffentliche Profil verfügbar", show: (v) => num(v.saves) },
  { key: "engagement", label: "Engagement", hint: "Likes, Kommentare und Geteilt im Verhältnis zu den Aufrufen", show: (v) => pct(v.engagement) },
  { key: "vs_median", label: "Vergleich", hint: "Aufrufe im Verhältnis zum mittleren Video (Median) dieses Kontos", show: (v) => factor(v.vs_median) },
];

function Cover({ v }: { v: TikTokVideo }) {
  const [broken, setBroken] = useState(false);
  return <span className="tt-cover">{v.cover_url && !broken && <img src={v.cover_url} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setBroken(true)} />}</span>;
}

function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return <div className="tt-stat glass"><span className="label">{label}</span><strong>{value}</strong>{note && <span className="subtle">{note}</span>}</div>;
}

function VideoDialog({ video, onClose }: { video: TikTokVideo | null; onClose: () => void }) {
  const nav = useNavigate();
  const q = useQuery({ queryKey: ["tiktok", "video", video?.id], queryFn: () => api.tiktokVideo(video!.id), enabled: !!video });
  const history = (q.data?.history ?? []).filter((h): h is typeof h & { views: number } => h.views != null);
  return (
    <Dialog open={!!video} onOpenChange={(o) => !o && onClose()} wide title={video?.title || "Video"}>
      {video && (
        <>
          <div className="row" style={{ flexWrap: "wrap" }}>
            {video.posted_at && <span className="badge">Hochgeladen {fmtDay(video.posted_at, true)}</span>}
            {video.duration > 0 && <span className="badge tnum">{fmtTime(video.duration)}</span>}
            {video.clip && <span className="badge accent">Viralitäts-Score {Math.round(video.clip.virality)}</span>}
            <span className="spacer" />
            {video.clip && <Button onClick={() => nav(`/p/${video.clip!.project_id}`)}><Pencil />Clip öffnen</Button>}
            <a className="btn" href={video.url} target="_blank" rel="noreferrer"><ExternalLink />Auf TikTok</a>
          </div>
          <dl className="tt-detail">{COLS.map((c) => <div key={c.key}><dt title={c.hint}>{c.label}</dt><dd className="tnum">{c.show(video)}</dd></div>)}</dl>
          <span className="eyebrow">Verlauf der Aufrufe</span>
          {history.length > 1 ? <HistoryChart data={history} />
            : <span className="muted" style={{ fontSize: "var(--text-sm)" }}>{q.isError ? "Der Verlauf ließ sich nicht laden." : q.isPending ? "Lädt …" : "Bisher gibt es einen Messwert. Ab dem nächsten Abruf erscheint hier der Verlauf."}</span>}
        </>
      )}
    </Dialog>
  );
}

export function TikTokPage() {
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const [account, setAccount] = useState("");
  const [days, setDays] = useState<"7" | "28" | "90">("28");
  const [sort, setSort] = useState<SortKey>("posted_at");
  const [connect, setConnect] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  const q = useQuery({
    queryKey: ["tiktok", "overview", account, days], queryFn: () => api.tiktokOverview(account, Number(days)),
    placeholderData: (old) => old, refetchInterval: 300_000,
  });
  const sync = useMutation({
    mutationFn: api.tiktokSync,
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["tiktok"] });
      if (r.failed) useToasts.getState().push({ kind: "error", title: "Nicht alle Konten abgerufen", body: "Der Grund steht oben auf der Seite." });
      else toast.success("Zahlen aktualisiert", `${r.videos} Videos abgerufen.`);
    },
    onError: (e) => toast.error(e),
  });

  // Rückkehr von der TikTok-Anmeldung
  useEffect(() => {
    const error = params.get("error");
    if (error) useToasts.getState().push({ kind: "error", title: "TikTok-Anmeldung fehlgeschlagen", body: error });
    else if (params.get("connected")) toast.success("TikTok-Konto verbunden");
    else return;
    setParams({}, { replace: true });
  }, [params, setParams]);

  const data = q.data;
  const accounts = data?.accounts ?? [];
  useEffect(() => { if (account && data && !data.accounts.some((a) => a.id === account)) setAccount(""); }, [account, data]);
  const videos = useMemo(() => [...(data?.videos ?? [])].sort((a, b) => {
    const x = a[sort], y = b[sort];
    if (x == null || y == null) return x == null ? (y == null ? 0 : 1) : -1; // Unbekanntes ans Ende
    return typeof x === "string" ? String(y).localeCompare(x) : Number(y) - x;
  }), [data, sort]);

  if (q.isError && !data) return <div className="page-inner"><div className="empty glass subtle"><AlertTriangle /><div>{q.error.message}</div><Button onClick={() => q.refetch()}>Erneut versuchen</Button></div></div>;
  if (!data) return <div className="page-inner"><div className="empty">Lädt …</div></div>;

  const dialog = <ConnectDialog open={connect} onOpenChange={setConnect} accounts={accounts} />;
  if (!accounts.length) {
    return (
      <div className="page-inner">
        <div className="empty glass subtle">
          <ChartColumn />
          <div>Verbinde dein TikTok-Konto, um Aufrufe, Likes und Zuwachs für jedes Video zu sehen.</div>
          <Button variant="primary" onClick={() => setConnect(true)}><Plus />TikTok verbinden</Button>
        </div>
        {dialog}
      </div>
    );
  }
  const t = data.totals;
  const since = data.tracking_since ? `Seit ${fmtDay(data.tracking_since)} aufgezeichnet` : undefined;
  return (
    <div className="page-inner">
      <div className="row" style={{ flexWrap: "wrap" }}>
        {accounts.length > 1 && <Segmented value={account} onChange={setAccount} label="Konto" options={[{ value: "", label: "Alle Konten" }, ...accounts.map((a) => ({ value: a.id, label: a.username ? `@${a.username}` : a.display_name || "Konto" }))]} />}
        {accounts.length === 1 && <strong>{accounts[0].username ? `@${accounts[0].username}` : accounts[0].display_name}</strong>}
        <span className="subtle" style={{ fontSize: "var(--text-xs)" }}>{data.synced_at ? `Stand ${fmtRelative(data.synced_at)}` : "Noch nicht abgerufen"}</span>
        <span className="spacer" />
        <Button onClick={() => sync.mutate()} disabled={sync.isPending}><RefreshCw />{sync.isPending ? "Ruft ab …" : "Aktualisieren"}</Button>
        <Button onClick={() => setConnect(true)}><Plus />Konten</Button>
      </div>
      {accounts.filter((a) => a.error).map((a) => (
        <div key={a.id} className="error-box" role="alert"><AlertTriangle /><span><strong>{a.username ? `@${a.username}` : a.display_name || "Konto"}:</strong> {a.error}</span></div>
      ))}

      <div className="tt-stats" data-testid="tiktok-stats">
        <Stat label="Aufrufe gesamt" value={num(t.views)} note={`${t.videos} Videos`} />
        <Stat label="Neue Aufrufe, 24 Std." value={gain(t.views_24h)} note={t.views_24h == null ? since : undefined} />
        <Stat label="Neue Aufrufe, 7 Tage" value={gain(t.views_7d)} note={t.views_7d == null ? since : undefined} />
        <Stat label="Likes" value={num(t.likes)} />
        <Stat label="Engagement" value={pct(t.engagement)} />
      </div>

      <section className="card glass col" style={{ gap: "var(--space-3)" }}>
        <div className="row" style={{ flexWrap: "wrap" }}>
          <h3 className="grow" style={{ whiteSpace: "nowrap" }}>Neue Aufrufe pro Tag</h3>
          <Segmented value={days} onChange={setDays} label="Zeitraum" options={[{ value: "7", label: "7 Tage" }, { value: "28", label: "28 Tage" }, { value: "90", label: "90 Tage" }]} />
        </div>
        {data.daily.length ? <DailyChart data={data.daily} />
          : <span className="muted" style={{ fontSize: "var(--text-sm)" }}>TikTok liefert nur den aktuellen Stand. ClipForge zeichnet ihn ab jetzt auf, der Tagesverlauf erscheint ab morgen.</span>}
      </section>

      <section className="card glass tt-table-card">
        <div className="tt-scroll">
          <table className="tt-table" data-testid="tiktok-table">
            <thead><tr>
              <th aria-sort={sort === "posted_at" ? "descending" : undefined}><button onClick={() => setSort("posted_at")}>Video, neueste zuerst{sort === "posted_at" && <ArrowDown />}</button></th>
              {COLS.map((c) => {
                const b = <button onClick={() => setSort(c.key)}>{c.label}{sort === c.key && <ArrowDown />}</button>;
                return <th key={c.key} aria-sort={sort === c.key ? "descending" : undefined}>{c.hint ? <Tip label={c.hint}>{b}</Tip> : b}</th>;
              })}
            </tr></thead>
            <tbody>
              {videos.map((v) => (
                <tr key={v.id} onClick={() => setOpenId(v.id)} data-testid="tiktok-row">
                  <td><div className="tt-video"><Cover v={v} />
                    <div className="col" style={{ gap: 2, minWidth: 0 }}>
                      <button className="tt-title" onClick={(e) => { e.stopPropagation(); setOpenId(v.id); }}>{v.title || "Ohne Beschreibung"}</button>
                      <span className="subtle">{v.posted_at ? fmtDay(v.posted_at, true) : ""}{!v.listed && " · nicht mehr im Profil"}{v.clip && ` · Score ${Math.round(v.clip.virality)}`}</span>
                    </div></div></td>
                  {COLS.map((c) => <td key={c.key} className="tnum">{c.show(v)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!videos.length && <div className="empty">Noch keine Videos auf diesem Konto.</div>}
      </section>
      <span className="subtle" style={{ fontSize: "var(--text-xs)" }}>Wiedergabezeit, Zuschauerbindung und Traffic-Quellen gibt TikTok über diese Anbindung nicht heraus. Sie stehen nur in TikTok Studio.</span>
      <VideoDialog video={data.videos.find((v) => v.id === openId) ?? null} onClose={() => setOpenId(null)} />
      {dialog}
    </div>
  );
}
