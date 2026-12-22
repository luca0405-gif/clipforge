import { useQuery } from "@tanstack/react-query";
import { FolderOpen, Search } from "lucide-react";
import { AnimatePresence } from "motion/react";
import { useState } from "react";
import { Segmented } from "../../components/ui";
import { api } from "../../lib/api";
import { ProjectCard } from "./ProjectCard";

export function ProjectsPage() {
  const projects = useQuery({ queryKey: ["projects"], queryFn: api.projects, refetchInterval: 15_000 });
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<"all" | "youtube" | "twitch" | "local" | "out">("all");
  const all = projects.data ?? [];
  const out = all.filter((p) => p.sorted_out_clip).length;
  const list = all.filter((p) => (filter === "out" ? p.sorted_out_clip : !p.sorted_out_clip && (filter === "all" || p.platform === filter)) && (p.title + p.channel + p.url).toLowerCase().includes(q.toLowerCase()));
  return (
    <div className="page-inner">
      <div className="row" style={{ gap: "var(--space-3)", flexWrap: "wrap" }}>
        <div className="field glass subtle" style={{ width: 320 }}><Search /><input placeholder="Projekte durchsuchen" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <Segmented value={filter} onChange={setFilter} label="Plattform" options={[
          { value: "all", label: "Alle" }, { value: "youtube", label: "YouTube" }, { value: "twitch", label: "Twitch" }, { value: "local", label: "Dateien" },
          ...(out || filter === "out" ? [{ value: "out" as const, label: `Aussortiert (${out})` }] : []),
        ]} />
      </div>
      {list.length ? (
        <div className="grid-cards"><AnimatePresence>{list.map((p) => <ProjectCard key={p.id} p={p} />)}</AnimatePresence></div>
      ) : (
        <div className="empty glass subtle"><FolderOpen /><div>{projects.isLoading ? "Lädt …" : "Keine Projekte gefunden."}</div></div>
      )}
    </div>
  );
}
