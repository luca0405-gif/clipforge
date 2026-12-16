import { Gauge, Monitor, Moon, Palette, Sun } from "lucide-react";
import { useState } from "react";
import { useAppearance, type Fx, type Mode, type Theme } from "../design/appearance";
import { Button, Popover, Segmented } from "./ui";

export function ThemeTiles() {
  const { theme, setTheme } = useAppearance();
  const tiles: { id: Theme; label: string; bg: string }[] = [
    { id: "apple", label: "Apple Glass", bg: "linear-gradient(135deg,#5b8cff,#b06bff 55%,#3fd0e0)" },
    { id: "xiaomi", label: "Xiaomi Glass", bg: "radial-gradient(circle at 20% 20%,#ff8a5c,transparent 55%),radial-gradient(circle at 80% 70%,#3d8bff,transparent 55%),#1b2030" },
  ];
  return (
    <div className="theme-preview">
      {tiles.map((t) => (
        <button key={t.id} className="theme-tile" aria-pressed={theme === t.id} onClick={() => setTheme(t.id)} data-testid={`theme-${t.id}`}>
          <div className="tile-bg" style={{ background: t.bg }} />
          <div className="tile-glass glass" data-theme={t.id} style={{ borderRadius: t.id === "apple" ? 999 : 12 }}>{t.label}</div>
        </button>
      ))}
    </div>
  );
}

export function AppearanceControls() {
  const { mode, setMode, fx, setFx, detectedFx } = useAppearance();
  return (
    <>
      <div className="col">
        <span className="eyebrow">Design</span>
        <ThemeTiles />
      </div>
      <div className="col">
        <span className="eyebrow">Modus</span>
        <Segmented<Mode> block label="Farbmodus" value={mode} onChange={setMode} options={[
          { value: "light", label: <><Sun />Hell</> },
          { value: "dark", label: <><Moon />Dunkel</> },
          { value: "system", label: <><Monitor />System</> },
        ]} />
      </div>
      <div className="col">
        <span className="eyebrow">Effekte</span>
        <Segmented<Fx> block label="Effektstufe" value={fx} onChange={setFx} options={[
          { value: "auto", label: "Auto", title: `Automatisch (aktuell: ${detectedFx})` },
          { value: "full", label: "Voll", title: "Blur, Refraktion, animierter Hintergrund" },
          { value: "lite", label: "Leicht", title: "Weniger Blur, keine Refraktion" },
          { value: "off", label: "Aus", title: "Ohne Transparenzeffekte" },
        ]} />
        {fx === "auto" && <span className="subtle" style={{ fontSize: "var(--text-2xs)" }}><Gauge size={11} style={{ verticalAlign: -1 }} /> Erkannt: {detectedFx === "full" ? "Voll" : detectedFx === "lite" ? "Leicht" : "Aus"}</span>}
      </div>
    </>
  );
}

export function ThemeSwitcher() {
  const [open, setOpen] = useState(false);
  const theme = useAppearance((s) => s.theme);
  return (
    <Popover open={open} onOpenChange={setOpen}
      trigger={<Button aria-label="Darstellung" data-testid="theme-switcher"><Palette />{theme === "apple" ? "Apple Glass" : "Xiaomi Glass"}</Button>}>
      <AppearanceControls />
    </Popover>
  );
}
