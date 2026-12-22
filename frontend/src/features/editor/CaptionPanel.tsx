import { useQuery } from "@tanstack/react-query";
import { ChevronDown, RotateCcw, SlidersHorizontal } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import { Button, Segmented, Slider, Switch } from "../../components/ui";
import { useMotion } from "../../design/motion";
import { api } from "../../lib/api";
import type { CaptionOpts, CaptionStyleInfo, Clip, Project, WordAnim } from "../../lib/types";
import { useEditor } from "./store";

const ANIM_LABELS: Record<WordAnim, { label: string; title: string }> = {
  auto: { label: "Preset", title: "Animation des gewählten Stils" },
  reveal: { label: "Wort für Wort", title: "Wörter erscheinen beim Sprechen und federn ein" },
  pop: { label: "Pop", title: "Ganze Zeile sichtbar, gesprochenes Wort ploppt auf" },
  bounce: { label: "Bounce", title: "Wörter springen mit starkem Überschwingen ins Bild" },
  highlight: { label: "Highlight", title: "Ganze Zeile sichtbar, gesprochenes Wort wird farbig" },
  fade: { label: "Fade", title: "Wörter blenden nacheinander weich ein" },
  typewriter: { label: "Typewriter", title: "Buchstaben tippen sich ein" },
  slide: { label: "Slide", title: "Zeile gleitet von unten ein" },
  group: { label: "Zeile", title: "Ganze Zeile blendet weich ein" },
};

/** Entprellt einen Wert, damit die Vorschau beim Ziehen eines Reglers nicht bei jedem Schritt neu rendert. */
function useDebounced<T>(value: T, ms = 250): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

export function CaptionPanel({ project, clip }: { project: Project; clip: Clip | null }) {
  const { settings, setSettings } = useEditor();
  const m = useMotion();
  const [custom, setCustom] = useState(false);
  const catalog = useQuery({ queryKey: ["caption-styles"], queryFn: api.captionStyles, staleTime: Infinity });
  const styles = catalog.data?.styles ?? [];
  const style = styles.find((s) => s.id === settings.captions);
  const opts = settings.caption_opts ?? {};
  const setOpt = (p: Partial<CaptionOpts>) => setSettings({ caption_opts: { ...opts, ...p } });
  const customized = Object.values(opts).some((v) => v !== undefined && v !== null);

  const previewParams = useDebounced({
    style: settings.captions, opts, anim: settings.word_anim, glass: settings.glass_mode, aspect: settings.aspect, layout: settings.layout, headline: settings.headline,
    clip: clip?.id ?? null,
  });
  const [loaded, setLoaded] = useState<string | null>(null);
  const previewUrl = style ? api.captionPreview(previewParams) : null;

  const pick = (s: CaptionStyleInfo | null) => {
    // Beim Wechsel des Presets Anpassungen verwerfen – jedes Preset bringt eigene Farben und Schrift mit
    setSettings({ captions: s?.id ?? "none", caption_opts: null, word_anim: "auto" });
  };

  return (
    <div className="opt-group">
      <span className="eyebrow">Untertitel</span>
      <div className="cap-grid" role="listbox" aria-label="Untertitel-Stil">
        <button className="cap-tile none" role="option" aria-selected={settings.captions === "none"} onClick={() => pick(null)}>
          <span className="cap-thumb">Aus</span>
          <span className="cap-name">Keine</span>
        </button>
        {styles.map((s) => (
          <button key={s.id} className="cap-tile" role="option" aria-selected={settings.captions === s.id} title={s.description}
            onClick={() => pick(s)} data-testid={`cap-${s.id}`}>
            <img className="cap-thumb" loading="lazy" alt=""
              src={api.captionPreview({ style: s.id, glass: settings.glass_mode, clip: clip?.id ?? null, tile: true })} />
            <span className="cap-name">{s.label}</span>
          </button>
        ))}
      </div>

      {style && (
        <>
          <div className="cap-preview" style={{ aspectRatio: settings.aspect.replace(":", " / ") }}>
            {previewUrl && <img key={previewUrl} src={previewUrl} alt={`Vorschau ${style.label}`} data-testid="cap-preview"
              onLoad={() => setLoaded(previewUrl)} className={loaded === previewUrl ? "ready" : ""} />}
            <span className="cap-preview-label">{style.label}{customized ? " · angepasst" : ""}</span>
          </div>
          <span className="subtle" style={{ fontSize: "var(--text-2xs)" }}>
            Echte Render-Vorschau{clip ? " auf einem Bild aus dem Clip" : ""} – so sieht es im Export aus.
          </span>

          {style.glass && (
            <Segmented block label="Glas-Variante" value={settings.glass_mode} onChange={(glass_mode) => setSettings({ glass_mode })}
              options={[{ value: "dark", label: "Dunkles Glas" }, { value: "light", label: "Helles Glas" }]} />
          )}

          <span className="label">Animation</span>
          <div className="chips" role="group" aria-label="Animation">
            {(["auto", ...(catalog.data?.animations ?? [])] as WordAnim[]).map((a) => (
              <button key={a} className="chip" aria-pressed={settings.word_anim === a} title={ANIM_LABELS[a]?.title}
                onClick={() => setSettings({ word_anim: a })}>
                {a === "auto" ? `Preset (${ANIM_LABELS[style.animation].label})` : ANIM_LABELS[a]?.label ?? a}
              </button>
            ))}
          </div>

          <button className="cap-custom-toggle" aria-expanded={custom} onClick={() => setCustom(!custom)} data-testid="cap-customize">
            <SlidersHorizontal /> Anpassen {customized && <span className="dot" />}
            <ChevronDown className="chev" />
          </button>
          <AnimatePresence initial={false}>
            {custom && (
              <motion.div key="custom" className="col cap-custom" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }}
                exit={{ opacity: 0, height: 0 }} transition={m.transition}>
                <span className="label">Schrift</span>
                <label className="field">
                  <select aria-label="Schrift" value={opts.font ?? style.font} onChange={(e) => setOpt({ font: e.target.value })} data-testid="cap-font">
                    {(catalog.data?.fonts ?? []).map((f) => <option key={f.id} value={f.id}>{f.label}</option>)}
                  </select>
                </label>
                <div className="cap-colors">
                  <ColorField label="Text" value={opts.color ?? style.color} onChange={(color) => setOpt({ color })} />
                  <ColorField label="Aktives Wort" value={opts.highlight ?? style.highlight} onChange={(highlight) => setOpt({ highlight })} />
                  {style.outline > 0 && <ColorField label="Kontur" value={opts.outline_color ?? style.outline_color} onChange={(outline_color) => setOpt({ outline_color })} />}
                  {style.box_color && <ColorField label="Box" value={opts.box_color ?? style.box_color} onChange={(box_color) => setOpt({ box_color })} />}
                  {style.glow_color && <ColorField label="Glow" value={opts.glow_color ?? style.glow_color} onChange={(glow_color) => setOpt({ glow_color })} />}
                </div>
                <span className="label">Größe: {Math.round((opts.size ?? 1) * 100)} %</span>
                <Slider value={opts.size ?? 1} min={0.5} max={1.8} step={0.05} onChange={(size) => setOpt({ size })} label="Schriftgröße" />
                <span className="label">Position: {posLabel(opts.position ?? style.position)}</span>
                <Slider value={opts.position ?? style.position} min={0.1} max={0.96} step={0.01} onChange={(position) => setOpt({ position })} label="Vertikale Position" />
                {style.outline > 0 && (
                  <>
                    <span className="label">Kontur: {Math.round((opts.outline ?? 1) * 100)} %</span>
                    <Slider value={opts.outline ?? 1} min={0} max={2.5} step={0.05} onChange={(outline) => setOpt({ outline })} label="Konturstärke" />
                  </>
                )}
                <span className="label">Wörter pro Zeile: {opts.max_words ?? style.max_words}</span>
                <Slider value={opts.max_words ?? style.max_words} min={1} max={8} step={1} onChange={(max_words) => setOpt({ max_words })} label="Wörter pro Zeile" />
                <label className="row" style={{ fontSize: "var(--text-sm)" }}>
                  <Switch checked={opts.uppercase ?? style.uppercase} onChange={(uppercase) => setOpt({ uppercase })} label="Großbuchstaben" />Großbuchstaben
                </label>
                <Button size="sm" variant="ghost" onClick={() => setSettings({ caption_opts: null })} disabled={!customized}>
                  <RotateCcw />Auf Preset zurücksetzen
                </Button>
              </motion.div>
            )}
          </AnimatePresence>
        </>
      )}
      {settings.captions !== "none" && !project.has_transcript && (
        <span className="subtle" style={{ fontSize: "var(--text-2xs)" }}>Kein Projekt-Transkript: Der Clipbereich wird beim Export transkribiert.</span>
      )}
    </div>
  );
}

function posLabel(p: number): string {
  return p < 0.35 ? "oben" : p < 0.62 ? "Mitte" : p < 0.82 ? "unteres Drittel" : "unten";
}

function ColorField({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  return (
    <label className="cap-color" title={label}>
      <input type="color" value={value.toLowerCase()} onChange={(e) => onChange(e.target.value.toUpperCase())} aria-label={label} />
      <span>{label}</span>
    </label>
  );
}
