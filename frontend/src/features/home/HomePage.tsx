import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowRight, FileVideo, Link2, MonitorPlay as Youtube, Sparkles, Tv } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { toast } from "../../components/toasts";
import { Button, ErrorBox, Switch } from "../../components/ui";
import { useMotion } from "../../design/motion";
import { api, ApiError } from "../../lib/api";
import { detectPlatform } from "../../lib/format";
import { ProjectCard } from "./ProjectCard";

const PLATFORM = {
  youtube: { icon: Youtube, color: "#ff3b30", label: "YouTube" },
  twitch: { icon: Tv, color: "#a970ff", label: "Twitch" },
  local: { icon: FileVideo, color: "var(--accent)", label: "Datei" },
};

export function HomePage() {
  const nav = useNavigate();
  const m = useMotion();
  const [url, setUrl] = useState("");
  const [auto, setAuto] = useState(true);
  const [transcribe, setTranscribe] = useState(true);
  const platform = detectPlatform(url);
  const projects = useQuery({ queryKey: ["projects"], queryFn: api.projects, select: (all) => all.filter((p) => !p.sorted_out_clip) });
  const create = useMutation({
    mutationFn: () => api.createProject(url, auto, { transcribe }),
    onSuccess: (p) => {
      toast.info("Import gestartet", p.title || "Metadaten und Arbeitskopie werden geladen …");
      nav(`/p/${p.id}`);
    },
  });
  const P = platform ? PLATFORM[platform] : null;
  const isLive = platform === "twitch" && /twitch\.tv\/[A-Za-z0-9_]+\/?$/.test(url.trim());

  return (
    <div className="page-inner">
      <motion.section className="hero glass refract" {...m.list}>
        <span className="badge accent"><Sparkles />Automatische Highlights · Untertitel · 9:16</span>
        <h1>Aus langen Videos werden Clips.</h1>
        <p className="muted">YouTube- oder Twitch-Link einfügen. ClipForge lädt eine Arbeitskopie, findet die besten Momente über Transkript, Lautstärke, Chat und „Meistgesehen“, und rendert in maximaler Qualität.</p>
        <form className="url-bar glass strong refract" onSubmit={(e) => { e.preventDefault(); if (url.trim()) create.mutate(); }}>
          <span className="platform" style={{ background: P ? `color-mix(in oklab, ${P.color} 22%, transparent)` : "transparent", color: P?.color }}>
            <AnimatePresence mode="wait">
              <motion.span key={platform ?? "none"} initial={{ scale: 0.5, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} exit={{ scale: 0.5, opacity: 0 }} transition={m.quick} style={{ display: "grid" }}>
                {P ? <P.icon size={17} /> : <Link2 size={17} className="subtle" />}
              </motion.span>
            </AnimatePresence>
          </span>
          <input autoFocus value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://www.youtube.com/watch?v=…  ·  twitch.tv/videos/…  ·  C:\Videos\stream.mp4" aria-label="Video-Link" data-testid="url-input" />
          <Button variant="primary" size="lg" type="submit" disabled={!url.trim() || create.isPending}>
            {create.isPending ? "Startet …" : "Clips erstellen"} <ArrowRight />
          </Button>
        </form>
        <div className="hero-options">
          <label><Switch checked={auto} onChange={setAuto} label="Highlights automatisch erkennen" />Highlights automatisch erkennen</label>
          <label><Switch checked={transcribe} onChange={setTranscribe} label="Transkribieren" />Transkribieren (Whisper)</label>
        </div>
        {isLive && <span className="muted" style={{ fontSize: "var(--text-sm)" }}>Das sieht nach einem Live-Kanal aus. Für laufende Streams nutze <Link to="/live">Live-Clipping</Link>.</span>}
        {create.error && <div style={{ width: "min(760px,100%)", textAlign: "left" }}><ErrorBox error={create.error instanceof ApiError ? create.error : { message: String(create.error) }} /></div>}
      </motion.section>

      <section className="col" style={{ gap: "var(--space-4)" }}>
        <div className="section-title"><h2>Zuletzt</h2><span className="spacer" /><Link to="/projects">Alle Projekte</Link></div>
        {projects.data && projects.data.length > 0 ? (
          <div className="grid-cards">
            <AnimatePresence>{projects.data.slice(0, 8).map((p) => <ProjectCard key={p.id} p={p} />)}</AnimatePresence>
          </div>
        ) : (
          <div className="empty glass subtle"><Sparkles /><div>Noch keine Projekte. Füge oben deinen ersten Link ein.</div></div>
        )}
      </section>
    </div>
  );
}
