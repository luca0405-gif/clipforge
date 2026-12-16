import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Cpu, RefreshCw, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { AppearanceControls } from "../../components/ThemeSwitcher";
import { toast } from "../../components/toasts";
import { Button, Field } from "../../components/ui";
import { api } from "../../lib/api";
import type { Settings } from "../../lib/types";

const SELECTS: Record<string, { label: string; options: [string, string][] }> = {
  quality: { label: "Standard-Qualität", options: [["max", "Maximal (x264 slow, CRF 16)"], ["high", "Hoch (GPU, CQ 19)"], ["fast", "Schnell"]] },
  encoder: { label: "Encoder", options: [["auto", "Automatisch"], ["libx264", "x264 (CPU)"], ["h264_nvenc", "NVIDIA NVENC"], ["h264_qsv", "Intel Quick Sync"], ["h264_amf", "AMD AMF"]] },
  whisper_model: { label: "Whisper-Modell", options: [["auto", "Automatisch (GPU: large-v3, CPU: large-v3-turbo)"], ["large-v3", "large-v3 (beste Qualität)"], ["large-v3-turbo", "large-v3-turbo"], ["medium", "medium"], ["small", "small (schnell)"], ["base", "base"]] },
  whisper_device: { label: "Whisper-Gerät", options: [["auto", "Automatisch"], ["cuda", "GPU (CUDA)"], ["cpu", "CPU"]] },
  cookies_from_browser: { label: "Cookies aus Browser (für Login/Alter/Mitglieder)", options: [["", "Keine"], ["firefox", "Firefox"], ["chrome", "Chrome"], ["edge", "Edge"], ["brave", "Brave"]] },
};
const TEXTS: Record<string, string> = {
  whisper_language: "Sprache (leer = automatisch, z. B. de)",
  cookies_file: "cookies.txt (Pfad)",
  ffmpeg_path: "ffmpeg-Pfad (leer = PATH)",
  twitch_downloader_path: "TwitchDownloaderCLI-Pfad",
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
            <Field key={k} label={l}><div className="field"><input value={String(draft[k] ?? "")} onChange={(e) => setDraft({ ...draft, [k]: e.target.value })} /></div></Field>
          ))}
          <Field label={`Max. Quellauflösung für Export: ${draft.export_max_height ?? 2160}p`}>
            <div className="field"><select value={String(draft.export_max_height ?? 2160)} onChange={(e) => setDraft({ ...draft, export_max_height: Number(e.target.value) })}>
              {[2160, 1440, 1080, 720].map((h) => <option key={h} value={h}>{h}p</option>)}
            </select></div>
          </Field>
          <Button variant="primary" onClick={() => save.mutate()} disabled={save.isPending}>Speichern</Button>
        </section>
      </div>
    </div>
  );
}
