import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Eraser, HardDrive } from "lucide-react";
import { Fragment, useState } from "react";
import { toast } from "../../components/toasts";
import { Button, Field, Slider, Switch } from "../../components/ui";
import { api } from "../../lib/api";
import { fmtBytes, fmtRelative } from "../../lib/format";
import type { CleanupResult, Settings } from "../../lib/types";

const PARTS = [
  { key: "sources", label: "Quellvideos (Arbeitskopien)", color: "var(--accent)" },
  { key: "exports", label: "Fertige Exporte", color: "var(--success)" },
  { key: "analysis", label: "Analyse, Transkripte, Zwischenstände", color: "rgb(var(--ambient-2))" },
  { key: "models", label: "KI-Modelle", color: "var(--warning)" },
  { key: "cache", label: "Vorschau-Cache", color: "var(--fg-subtle)" },
  { key: "live", label: "Live-Puffer", color: "var(--danger)" },
] as const;
const KIND: Record<string, string> = { temp: "Zwischendateien", orphan: "Reste gelöschter Projekte", source: "Alte Quellvideos", cache: "Cache" };

/** Speicherbelegung + Aufräum-Regeln. Fertige Exporte werden nie automatisch gelöscht. */
export function StorageCard({ draft, setDraft, onSave, saving }: {
  draft: Settings; setDraft: (s: Settings) => void; onSave: () => void; saving: boolean;
}) {
  const qc = useQueryClient();
  const usage = useQuery({ queryKey: ["storage"], queryFn: api.storage });
  const [preview, setPreview] = useState<CleanupResult | null>(null);
  const dry = useMutation({ mutationFn: () => api.cleanup(true), onSuccess: setPreview, onError: (e) => toast.error(e) });
  const run = useMutation({
    mutationFn: () => api.cleanup(false),
    onSuccess: (r) => {
      setPreview(null);
      toast.success("Aufgeräumt", r.count ? `${fmtBytes(r.freed_bytes)} freigegeben (${r.count} Einträge).` : "Es gab nichts aufzuräumen.");
      qc.invalidateQueries({ queryKey: ["storage"] });
      qc.invalidateQueries({ queryKey: ["projects"] });
    },
    onError: (e) => toast.error(e),
  });
  const u = usage.data;
  const total = u ? Math.max(1, u.total) : 1;
  const keep = Number(draft.keep_sources_days ?? 14);
  const limit = Number(draft.storage_limit_gb ?? 0);

  return (
    <section className="card glass refract col" style={{ gap: "var(--space-3)" }} data-testid="storage-card">
      <div className="row"><HardDrive size={18} /><h3 className="grow">Speicher</h3>
        {u && <span className="muted tnum" style={{ fontSize: "var(--text-sm)" }}>{fmtBytes(u.total)}{u.disk_free ? ` · ${fmtBytes(u.disk_free)} frei` : ""}</span>}
      </div>
      {u && (
        <>
          <div className="storage-bar" aria-hidden>{PARTS.map((p) => <span key={p.key} style={{ width: `${(100 * u[p.key]) / total}%`, background: p.color }} />)}</div>
          <div className="storage-legend tnum">
            {PARTS.filter((p) => u[p.key] > 0).map((p) => (
              <Fragment key={p.key}><span><i style={{ background: p.color }} />{p.label}</span><span className="muted">{fmtBytes(u[p.key])}</span></Fragment>
            ))}
          </div>
          <span className="subtle" style={{ fontSize: "var(--text-xs)" }}>
            {u.reclaimable > 0 ? `Nach den Regeln freigebbar: ${fmtBytes(u.reclaimable)}.` : "Nichts aufzuräumen."}
            {u.last_run ? ` Zuletzt aufgeräumt ${fmtRelative(u.last_run.at)} (${fmtBytes(u.last_run.freed_bytes)}).` : ""}
          </span>
        </>
      )}
      <label className="row" style={{ fontSize: "var(--text-sm)" }}>
        <Switch checked={draft.cleanup_auto !== false} onChange={(cleanup_auto) => setDraft({ ...draft, cleanup_auto })} label="Automatisch aufräumen" />
        Automatisch aufräumen (beim Start und alle 6 h)
      </label>
      <Field label={keep ? `Quellvideos nach ${keep} Tagen ohne Nutzung löschen` : "Quellvideos nie automatisch löschen"}>
        <Slider value={keep} min={0} max={60} step={1} onChange={(keep_sources_days) => setDraft({ ...draft, keep_sources_days })} label="Aufbewahrung Quellvideos" />
      </Field>
      <Field label="Speicherlimit (älteste Quellvideos zuerst löschen)">
        <div className="field"><select value={String(limit)} onChange={(e) => setDraft({ ...draft, storage_limit_gb: Number(e.target.value) })}>
          {[0, 20, 50, 100, 200, 500].map((g) => <option key={g} value={g}>{g ? `${g} GB` : "Kein Limit"}</option>)}
        </select></div>
      </Field>
      <span className="subtle" style={{ fontSize: "var(--text-xs)" }}>
        Gelöscht werden nur Dinge, die ClipForge wiederherstellen kann: Zwischendateien abgebrochener Jobs (älter als {draft.temp_max_age_hours ?? 24} h), Reste gelöschter Projekte und Arbeitskopien. Analyse, Clips, Scores und fertige Exporte bleiben immer erhalten; eine Arbeitskopie lädst du im Projekt mit „Quelle neu laden“ zurück.
      </span>
      {preview && (
        <div className="col" style={{ gap: 4, fontSize: "var(--text-xs)" }} data-testid="cleanup-preview">
          <strong>Vorschau: {fmtBytes(preview.freed_bytes)} in {preview.count} Einträgen</strong>
          {Object.entries(preview.by_kind).map(([k, v]) => <span key={k} className="muted">{KIND[k] ?? k}: {fmtBytes(v)}</span>)}
          {Object.entries(preview.items.reduce<Record<string, number>>((a, i) => ({ ...a, [i.reason]: (a[i.reason] ?? 0) + 1 }), {})).slice(0, 4)
            .map(([r, n]) => <span key={r} className="subtle" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{n > 1 ? `${n}× ` : ""}{r}</span>)}
        </div>
      )}
      <div className="row" style={{ flexWrap: "wrap" }}>
        <Button onClick={onSave} disabled={saving}>Regeln speichern</Button>
        <span className="spacer" />
        <Button variant="ghost" onClick={() => dry.mutate()} disabled={dry.isPending}>Vorschau</Button>
        <Button variant="primary" onClick={() => run.mutate()} disabled={run.isPending} data-testid="cleanup-now"><Eraser />Jetzt aufräumen</Button>
      </div>
    </section>
  );
}
