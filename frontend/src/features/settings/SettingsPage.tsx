import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Cpu, RefreshCw, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { AppearanceControls } from "../../components/ThemeSwitcher";
import { toast } from "../../components/toasts";
import { Button, Field, Slider, Switch } from "../../components/ui";
import { api } from "../../lib/api";
import type { Settings } from "../../lib/types";
import { StorageCard } from "./StorageCard";

const SELECTS: Record<string, { label: string; options: [string, string][] }> = {
  quality: { label: "Standard-Qualität", options: [["max", "Maximal (NVENC p7 Zwei-Pass bzw. x264 slow CRF 16)"], ["high", "Hoch (GPU, CQ 19)"], ["fast", "Schnell"]] },
  encoder: { label: "Encoder", options: [["auto", "Automatisch (siehe GPU bevorzugen)"], ["libx264", "x264 (CPU)"], ["h264_nvenc", "NVIDIA NVENC"], ["h264_qsv", "Intel Quick Sync"], ["h264_amf", "AMD AMF"]] },
  whisper_model: { label: "Whisper-Modell", options: [["auto", "Automatisch (GPU: large-v3, CPU: large-v3-turbo)"], ["large-v3", "large-v3 (beste Qualität)"], ["large-v3-turbo", "large-v3-turbo"], ["medium", "medium"], ["small", "small (schnell)"], ["base", "base"]] },
  whisper_device: { label: "Transkription", options: [["auto", "Automatisch (schnellste)"], ["vulkan", "Schnell (GPU, Vulkan)"], ["cuda", "GPU (NVIDIA CUDA)"], ["cpu", "Genau (CPU)"]] },
  ai_metadata: { label: "Upload-Texte (Titel, Beschreibung, Hashtags)", options: [["auto", "Claude, falls Zugang vorhanden – sonst lokal"], ["claude", "Immer Claude"], ["local", "Nur lokal (ohne KI)"]] },
  ai_highlights: { label: "Highlights nach Inhalt auswählen", options: [["off", "Aus (nur Messwerte, kostenlos)"], ["claude", "Mit Claude (braucht API-Schlüssel, kostet pro Analyse)"]] },
  cookies_from_browser: { label: "Cookies aus Browser (für Login/Alter/Mitglieder)", options: [["", "Keine"], ["firefox", "Firefox"], ["chrome", "Chrome"], ["edge", "Edge"], ["brave", "Brave"]] },
};
const TEXTS: Record<string, string> = {
  whisper_language: "Sprache (leer = automatisch, z. B. de)",
  cookies_file: "cookies.txt (Pfad)",
  ffmpeg_path: "ffmpeg-Pfad (leer = PATH)",
  twitch_downloader_path: "TwitchDownloaderCLI-Pfad",
  anthropic_api_key: "Anthropic-API-Schlüssel (optional, für Texte und Auswahl)",
};

export function SettingsPage() {
  const qc = useQueryClient();
  const sys = useQuery({ queryKey: ["system"], queryFn: api.system });
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings });
  const [draft, setDraft] = useState<Settings>({});
  useEffect(() => { if (settings.data) setDraft(settings.data); }, [settings.data]);
  const save = useMutation({
    mutationFn: () => api.saveSettings(draft),
    onSuccess: () => { toast.success("Gespeichert"); qc.invalidateQueries({ queryKey: ["settings"] }); qc.invalidateQueries({ queryKey: ["system"] }); },
    onError: (e) => toast.error(e),
  });

  return (
    <div className="page-inner">
      <div className="settings-grid">
        <section className="card glass refract col" style={{ gap: "var(--space-5)" }} data-testid="appearance-card">
          <h3>Darstellung</h3>
          <AppearanceControls />
        </section>

        <section className="card glass refract col">
          <div className="row"><h3 className="grow">Systemprüfung</h3><Button size="sm" variant="ghost" onClick={() => sys.refetch()}><RefreshCw />Prüfen</Button></div>
          {sys.data && (
            <>
              {sys.data.binaries.map((b) => (
                <div key={b.name} className="bin-row">
                  {b.found ? <CheckCircle2 size={18} style={{ color: "var(--success)" }} /> : <XCircle size={18} style={{ color: b.required ? "var(--danger)" : "var(--warning)" }} />}
                  <div className="col grow" style={{ gap: 2 }}>
                    <div className="row"><strong style={{ fontSize: "var(--text-sm)" }}>{b.name}</strong><span className="subtle mono" style={{ fontSize: "var(--text-2xs)" }}>{b.version}</span>{!b.required && <span className="badge">optional</span>}</div>
                    <span className="muted" style={{ fontSize: "var(--text-xs)" }}>{b.purpose}</span>
                    {!b.found && <code className="mono" style={{ fontSize: "var(--text-2xs)", userSelect: "all" }}>{b.hint}</code>}
                  </div>
                </div>
              ))}
              <div className="row" style={{ flexWrap: "wrap", marginTop: 8 }}>
                <Cpu size={14} className="subtle" />
                {sys.data.encoders.map((e) => <span key={e} className="badge">{e}</span>)}
                <span className={`badge ${sys.data.cuda ? "success" : ""}`}>CUDA {sys.data.cuda ? "verfügbar" : "nicht verfügbar"}</span>
              </div>
            </>
          )}
        </section>

        <section className="card glass refract col" style={{ gap: "var(--space-3)" }}>
          <h3>Verarbeitung</h3>
          {Object.entries(SELECTS).map(([k, s]) => (
            <Field key={k} label={s.label}>
              <div className="field"><select value={String(draft[k] ?? "")} onChange={(e) => setDraft({ ...draft, [k]: e.target.value })}>
                {s.options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select></div>
            </Field>
          ))}
          {Object.entries(TEXTS).map(([k, l]) => (
            <Field key={k} label={l}><div className="field"><input type={k.endsWith("_key") ? "password" : "text"} autoComplete="off" value={String(draft[k] ?? "")} onChange={(e) => setDraft({ ...draft, [k]: e.target.value })} /></div></Field>
          ))}
          <label className="row" style={{ fontSize: "var(--text-sm)" }}>
            <Switch checked={draft.prefer_gpu !== false} onChange={(prefer_gpu) => setDraft({ ...draft, prefer_gpu })} label="GPU bevorzugen" />
            Grafikkarte bevorzugen (NVENC / Quick Sync / AMF), auch bei „Maximal“
          </label>
          <label className="row" style={{ fontSize: "var(--text-sm)" }}>
            <Switch checked={draft.audio_events !== false} onChange={(audio_events) => setDraft({ ...draft, audio_events })} label="Reaktionen im Ton erkennen" />
            Lachen, Schreie und Jubel im Ton erkennen (lokal, lädt einmalig 46 MB)
          </label>
          <Field label={`Auto-Watch: Twitch-Kanäle alle ${draft.watch_interval ?? 120} s prüfen`}>
            <Slider value={Number(draft.watch_interval ?? 120)} min={30} max={600} step={30} onChange={(watch_interval) => setDraft({ ...draft, watch_interval })} label="Prüfintervall" />
          </Field>
          <Field label={`Score-Feedback: Aufrufe alle ${draft.stats_interval_hours ?? 6} h abrufen`}>
            <Slider value={Number(draft.stats_interval_hours ?? 6)} min={1} max={48} step={1} onChange={(stats_interval_hours) => setDraft({ ...draft, stats_interval_hours })} label="Abrufintervall" />
          </Field>
          <Field label={`Max. Quellauflösung für Export: ${draft.export_max_height ?? 2160}p`}>
            <div className="field"><select value={String(draft.export_max_height ?? 2160)} onChange={(e) => setDraft({ ...draft, export_max_height: Number(e.target.value) })}>
              {[2160, 1440, 1080, 720].map((h) => <option key={h} value={h}>{h}p</option>)}
            </select></div>
          </Field>
          <Button variant="primary" onClick={() => save.mutate()} disabled={save.isPending}>Speichern</Button>
        </section>

        <StorageCard draft={draft} setDraft={setDraft} onSave={() => save.mutate()} saving={save.isPending} />
      </div>
    </div>
  );
}
