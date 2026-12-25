import * as RTooltip from "@radix-ui/react-tooltip";
import { ChartColumn, Film, FolderOpen, Library, Plus, Radio, Settings } from "lucide-react";
import { AnimatePresence, LayoutGroup, motion } from "motion/react";
import { useEffect } from "react";
import { NavLink, Route, Routes, useLocation, useParams } from "react-router";
import { JobsDock } from "../components/JobsDock";
import { ThemeSwitcher } from "../components/ThemeSwitcher";
import { ListenVolume } from "../components/Volume";
import { Toasts } from "../components/toasts";
import { applyAppearance, detectFx, useAppearance } from "../design/appearance";
import { useMotion } from "../design/motion";
import { RefractionFilter } from "../design/RefractionFilter";
import { EditorPage } from "../features/editor/EditorPage";
import { HomePage } from "../features/home/HomePage";
import { ProjectsPage } from "../features/home/ProjectsPage";
import { LibraryPage } from "../features/library/LibraryPage";
import { LivePage } from "../features/live/LivePage";
import { SettingsPage } from "../features/settings/SettingsPage";
import { ConnectPage } from "../features/tiktok/ConnectPage";
import { TikTokPage } from "../features/tiktok/TikTokPage";
import { EMBEDDED } from "../lib/embed";
import { useEmbedBridge } from "../lib/embedBridge";
import { useJobs, useLiveUpdates } from "../lib/live";
import { useReloadAfterUpdate } from "../lib/update";

const NAV = [
  { to: "/", label: "Neuer Clip", icon: Plus, end: true },
  { to: "/projects", label: "Projekte", icon: FolderOpen },
  { to: "/library", label: "Bibliothek", icon: Library },
  { to: "/tiktok", label: "TikTok", icon: ChartColumn },
  { to: "/live", label: "Live", icon: Radio },
  { to: "/settings", label: "Einstellungen", icon: Settings },
];

function useAppearanceSync() {
  const s = useAppearance();
  useEffect(() => {
    applyAppearance(s);
  }, [s.theme, s.mode, s.fx, s.detectedFx]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    detectFx().then((f) => useAppearance.getState().setDetectedFx(f));
    const mq = window.matchMedia("(prefers-color-scheme: light)");
    const onChange = () => applyAppearance(useAppearance.getState());
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);
}

/** Je Projekt neu aufbauen: Reiter, Auswahl und Einstellungen des vorigen Clips sollen nicht stehen bleiben. */
function Editor() {
  const { id } = useParams();
  return <EditorPage key={id} />;
}

export function App() {
  useAppearanceSync();
  useLiveUpdates();
  useReloadAfterUpdate();
  useEmbedBridge();
  const m = useMotion();
  const location = useLocation();
  const connected = useJobs((s) => s.connected);
  const isEditor = location.pathname.startsWith("/p/");
  const title = NAV.find((n) => (n.end ? location.pathname === n.to : location.pathname.startsWith(n.to)))?.label ?? "Editor";

  if (location.pathname === "/tiktok/verbinden") {
    return (
      <RTooltip.Provider>
        <div className="ambient" aria-hidden><i /><i /><i /><i /></div>
        <ConnectPage />
        <Toasts />
      </RTooltip.Provider>
    );
  }

  return (
    <RTooltip.Provider>
      <RefractionFilter />
      <div className="ambient" aria-hidden><i /><i /><i /><i /></div>
      <div className="app">
        <nav className="sidebar glass refract" aria-label="Hauptnavigation">
          <div className="brand">
            <div className="brand-mark"><Film size={18} /></div>
            <span className="brand-name">ClipForge</span>
          </div>
          <LayoutGroup id="nav">
            {NAV.map((n) => (
              <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => `nav-item${isActive ? " active" : ""}`}>
                {({ isActive }) => (
                  <>
                    {isActive && <motion.span layoutId="nav-bg" className="nav-bg" transition={m.transition} />}
                    <n.icon />
                    <span>{n.label}</span>
                  </>
                )}
              </NavLink>
            ))}
          </LayoutGroup>
          <div className="sidebar-foot">
            {EMBEDDED && <ListenVolume label="Lautstärke in ClipForge" />}
            <span className="badge hide-sm" title={connected ? "Backend verbunden" : "Backend nicht erreichbar"} style={{ alignSelf: "flex-start" }}>
              <span className="dot" style={{ color: connected ? "var(--success)" : "var(--danger)" }} />
              {connected ? "Verbunden" : "Offline"}
            </span>
          </div>
        </nav>
        <main className="main">
          <header className="topbar glass refract">
            <h1>{title}</h1>
            {import.meta.env.VITE_DEMO === "1" && <span className="demo-badge" title="Beispieldaten, nichts wird wirklich geladen oder gerendert">Demo</span>}
            <span className="spacer" />
            <ListenVolume label="Lautstärke in ClipForge" />
            <ThemeSwitcher />
          </header>
          <AnimatePresence mode="wait">
            <motion.div key={isEditor ? "editor" : location.pathname} className="page" initial={{ opacity: 0, y: 10, filter: "blur(4px)" }}
              animate={{ opacity: 1, y: 0, filter: "blur(0px)" }} exit={{ opacity: 0, y: -6, transition: { duration: 0.12 } }} transition={m.transition}>
              <Routes location={location}>
                <Route path="/" element={<HomePage />} />
                <Route path="/projects" element={<ProjectsPage />} />
                <Route path="/p/:id" element={<Editor />} />
                <Route path="/library" element={<LibraryPage />} />
                <Route path="/tiktok" element={<TikTokPage />} />
                <Route path="/live" element={<LivePage />} />
                <Route path="/settings" element={<SettingsPage />} />
              </Routes>
            </motion.div>
          </AnimatePresence>
        </main>
      </div>
      <JobsDock />
      <Toasts />
    </RTooltip.Provider>
  );
}
