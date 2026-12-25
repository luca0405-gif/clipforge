import { Volume2, VolumeX } from "lucide-react";
import { useRef } from "react";
import { useApplyVolume, useListenVolume } from "../lib/volume";
import { Button, Slider } from "./ui";

export const volumeLabel = (v: number) => (v === 0 ? "Stumm" : `${Math.round(v * 100)} %`);

/** Regler fürs Anhören, überall derselbe Wert. */
export function ListenVolume({ label = "Lautstärke beim Anhören" }: { label?: string }) {
  const { level, muted, setLevel, toggleMute } = useListenVolume();
  return (
    <div className="listen-volume" title="Lautstärke beim Anhören, ändert das fertige Video nicht">
      <Button icon variant="ghost" onClick={toggleMute} aria-label={muted ? "Ton an" : "Ton aus"}>{muted ? <VolumeX /> : <Volume2 />}</Button>
      <Slider value={muted ? 0 : level} step={0.05} onChange={setLevel} label={label} />
    </div>
  );
}

/** Fertiges Video mit der gemeinsamen Lautstärke; der Regler im Videofenster stellt sie ebenfalls um. */
export function PreviewVideo({ src }: { src: string }) {
  const ref = useRef<HTMLVideoElement>(null);
  useApplyVolume(ref);
  return (
    <video ref={ref} className="preview-video" src={src} controls autoPlay playsInline
      onVolumeChange={(e) => {
        const { volume, muted } = e.currentTarget;
        const now = useListenVolume.getState();
        if (Math.abs(now.level - volume) > 0.001 || now.muted !== muted) useListenVolume.setState({ level: volume, muted });
      }} />
  );
}
