import { Pause, Play, Repeat, SkipBack, SkipForward, Volume2, VolumeX } from "lucide-react";
import { useEffect, useRef, useState, type PointerEvent as RPointerEvent } from "react";
import { Button, Slider, Tip } from "../../components/ui";
import { ambientFromElement, setAmbient } from "../../design/ambient";
import { api } from "../../lib/api";
import { fmtTime } from "../../lib/format";
import type { Project, Rect } from "../../lib/types";
import { useEditor } from "./store";

const RATIO: Record<string, number> = { "9:16": 9 / 16, "1:1": 1, "16:9": 16 / 9, "4:5": 4 / 5 };

const VOLUME_KEY = "clipforge.player-volume";
function savedVolume(): number {
  try {
    const v = parseFloat(localStorage.getItem(VOLUME_KEY) ?? "");
    return v > 0 && v <= 1 ? v : 1;
  } catch {
    return 1;
  }
}

export function Player({ project, clipRange }: { project: Project; clipRange: { start: number; end: number } | null }) {
  const ref = useRef<HTMLVideoElement>(null);
  const frameRef = useRef<HTMLDivElement>(null);
  const { setVideo, set, playing, time, duration, toggle, seek, loop, settings, setSettings, editRect } = useEditor();
  const [muted, setMuted] = useState(false);
  const [listen, setListen] = useState(savedVolume);
  const [box, setBox] = useState({ w: 0, h: 0 });

  useEffect(() => {
    setVideo(ref.current);
    return () => setVideo(null);
  }, [setVideo]);

  // Nur fürs Anhören; die Lautstärke im fertigen Video steht im Export-Bereich und ist hier bis 100 % mit zu hören
  const clipVolume = settings.volume ?? 1;
  useEffect(() => {
    if (ref.current) ref.current.volume = listen * Math.min(1, clipVolume);
  }, [listen, clipVolume]);
  const changeListen = (v: number) => {
    setListen(v);
    setMuted(v === 0);
    try { localStorage.setItem(VOLUME_KEY, String(v)); } catch { /* ohne Speicher gilt sie nur für diese Seite */ }
  };

  // Clip-Schleife: per Animation-Frame statt nur „timeupdate“ (feuert nur alle ~250 ms und gar nicht mehr,
  // wenn das Video am Clip-Ende zugleich zu Ende ist). Aktuelle Werte über Refs, damit nichts veraltet.
  const rangeRef = useRef(clipRange);
  const loopRef = useRef(loop);
  rangeRef.current = clipRange;
  loopRef.current = loop;
  useEffect(() => {
    const v = ref.current;
    if (!v) return;
    let raf = 0;
    const tick = () => {
      const r = rangeRef.current;
      if (loopRef.current && r && !v.paused && v.currentTime >= r.end - 0.03) v.currentTime = r.start;
      raf = requestAnimationFrame(tick);
    };
    const onPlay = () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(tick); };
    const onPause = () => cancelAnimationFrame(raf);
    const onEnded = () => {
      const r = rangeRef.current;
      if (loopRef.current && r) { v.currentTime = r.start; void v.play(); }
    };
    v.addEventListener("play", onPlay);
    v.addEventListener("pause", onPause);
    v.addEventListener("ended", onEnded);
    if (!v.paused) onPlay();
    return () => {
      cancelAnimationFrame(raf);
      v.removeEventListener("play", onPlay);
      v.removeEventListener("pause", onPause);
      v.removeEventListener("ended", onEnded);
    };
  }, []);

  // Darstellungsgröße für Overlays
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setBox({ w: el.clientWidth, h: el.clientHeight }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Umgebungsfarben aus dem Video (alle 4 s, nur wenn Seite sichtbar)
  useEffect(() => {
    const id = window.setInterval(() => {
      const v = ref.current;
      if (v && v.readyState >= 2 && !document.hidden) {
        const c = ambientFromElement(v);
        if (c) setAmbient(c);
      }
    }, 4000);
    return () => {
      window.clearInterval(id);
      setAmbient(null);
    };
  }, []);

  useEffect(() => {
    document.documentElement.toggleAttribute("data-playing", playing);
    return () => document.documentElement.removeAttribute("data-playing");
  }, [playing]);

  const srcRatio = box.w && box.h ? box.w / box.h : 16 / 9;
  const target = RATIO[settings.aspect] ?? 9 / 16;
  const showCrop = settings.layout === "crop" || settings.layout === "track" ? target < srcRatio - 0.01 : false;
  const winW = showCrop ? (target / srcRatio) * 100 : 100;
  const winLeft = Math.min(Math.max(settings.focus_x * 100 - winW / 2, 0), 100 - winW);

  const dragFocus = (e: RPointerEvent) => {
    if (!frameRef.current || settings.layout !== "crop") return;
    const rect = frameRef.current.getBoundingClientRect();
    const startX = e.clientX;
    const start = settings.focus_x;
    (e.target as Element).setPointerCapture(e.pointerId);
    const move = (ev: PointerEvent) => setSettings({ focus_x: Math.min(1, Math.max(0, start + (ev.clientX - startX) / rect.width)) });
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };

  return (
    <div className="player-wrap">
      <div className="player-frame" ref={frameRef}>
        <video ref={ref} src={api.mediaUrl(project.id)} preload="auto" playsInline muted={muted} data-testid="player"
          onPlay={() => set({ playing: true })} onPause={() => set({ playing: false })}
          onTimeUpdate={(e) => set({ time: e.currentTarget.currentTime })}
          onLoadedMetadata={(e) => {
            set({ duration: e.currentTarget.duration });
            const hint = project.meta?.start_hint;
            if (hint) e.currentTarget.currentTime = hint;
          }}
          onClick={toggle} />
        {showCrop && (
          <div className="crop-mask">
            <div className={`crop-window${settings.layout === "crop" ? " draggable" : ""}`} onPointerDown={dragFocus}
              style={{ left: `${winLeft}%`, width: `${winW}%` }} title={settings.layout === "crop" ? "Ziehen, um den Ausschnitt zu verschieben" : "Folgt automatisch dem Gesicht"} />
          </div>
        )}
        {settings.layout === "split" && (
          <RectEditor rect={settings.facecam} label="Facecam" active={editRect === "facecam"} frame={frameRef}
            onChange={(r) => setSettings({ facecam: r })} />
        )}
      </div>
      <div className="controls glass strong refract">
        <Tip label="5 s zurück (Shift + ←)"><Button icon variant="ghost" onClick={() => seek(time - 5)} aria-label="Zurück"><SkipBack /></Button></Tip>
        <Button icon variant="primary" onClick={toggle} aria-label={playing ? "Pause" : "Abspielen"} data-testid="play">{playing ? <Pause /> : <Play />}</Button>
        <Tip label="5 s vor (Shift + →)"><Button icon variant="ghost" onClick={() => seek(time + 5)} aria-label="Vor"><SkipForward /></Button></Tip>
        <span className="time">{fmtTime(time, true)} / {fmtTime(duration)}</span>
        <Tip label="Clip in Schleife (L)"><Button icon variant="ghost" onClick={() => set({ loop: !loop })} aria-pressed={loop} style={{ color: loop ? "var(--accent)" : undefined }} aria-label="Schleife"><Repeat /></Button></Tip>
        <Button icon variant="ghost" onClick={() => (listen === 0 ? changeListen(1) : setMuted(!muted))} aria-label="Ton">{muted ? <VolumeX /> : <Volume2 />}</Button>
        <div className="player-volume"><Slider value={muted ? 0 : listen} step={0.05} onChange={changeListen} label="Lautstärke beim Anhören" /></div>
      </div>
    </div>
  );
}

function RectEditor({ rect, onChange, label, frame, active }: {
  rect: Rect | null | undefined; onChange: (r: Rect) => void; label: string; frame: React.RefObject<HTMLDivElement | null>; active: boolean;
}) {
  const r = rect ?? { x: 0.68, y: 0.02, w: 0.3, h: 0.3 };
  const start = (e: RPointerEvent, mode: "move" | "resize") => {
    e.stopPropagation();
    const el = frame.current;
    if (!el) return;
    const b = el.getBoundingClientRect();
    const sx = e.clientX, sy = e.clientY;
    const o = { ...r };
    const move = (ev: PointerEvent) => {
      const dx = (ev.clientX - sx) / b.width, dy = (ev.clientY - sy) / b.height;
      if (mode === "move") onChange({ ...o, x: clamp(o.x + dx, 0, 1 - o.w), y: clamp(o.y + dy, 0, 1 - o.h) });
      else onChange({ ...o, w: clamp(o.w + dx, 0.05, 1 - o.x), h: clamp(o.h + dy, 0.05, 1 - o.y) });
    };
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };
  return (
    <div className="rect-edit" style={{ left: `${r.x * 100}%`, top: `${r.y * 100}%`, width: `${r.w * 100}%`, height: `${r.h * 100}%`, opacity: active || rect ? 1 : 0.75 }}
      onPointerDown={(e) => start(e, "move")} data-testid="facecam-rect">
      <span className="badge tag">{label}</span>
      <span className="handle" onPointerDown={(e) => start(e, "resize")} />
    </div>
  );
}

const clamp = (v: number, a: number, b: number) => Math.min(b, Math.max(a, v));
