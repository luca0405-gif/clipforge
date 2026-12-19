import { Plus, Sparkles, Trash2, Wand2 } from "lucide-react";
import { useMemo, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { Button, Segmented } from "../../components/ui";
import { ViralityBadge, ViralityWhy, factorsOf } from "../../components/Virality";
import { useMotion } from "../../design/motion";
import { fmtTime } from "../../lib/format";
import type { Clip, Project } from "../../lib/types";
import { useEditor } from "./store";

export function ClipList({ project, clips, onCreate, onRename, onDelete, onAnalyze, onExplain, analyzing, note }: {
  project: Project; clips: Clip[]; onCreate: () => void; onRename: (id: string, title: string) => void; onDelete: (id: string) => void;
  onAnalyze: () => void; onExplain?: () => void; analyzing: boolean; note?: string;
}) {
  const { selectedId, set, seek, inPoint, outPoint } = useEditor();
  const m = useMotion();
  const canCreate = inPoint != null && outPoint != null && outPoint > inPoint;
  const [sort, setSort] = useState<"viral" | "time">("viral");
  const ranked = useMemo(() => [...clips].sort((a, b) => b.virality - a.virality), [clips]);
  const rank = useMemo(() => new Map(ranked.map((c, i) => [c.id, i + 1])), [ranked]);
  const shown = sort === "viral" ? ranked : [...clips].sort((a, b) => a.start - b.start);
  return (
    <>
      <div className="row">
        <Button variant="primary" size="sm" onClick={onCreate} disabled={!canCreate} title="Bereich in der Timeline ziehen oder I/O setzen" data-testid="create-clip"><Plus />Clip aus Auswahl</Button>
        <span className="spacer" />
        <Button size="sm" onClick={onAnalyze} disabled={analyzing || !project.has_proxy}><Wand2 />{project.has_analysis ? "Neu analysieren" : "Highlights finden"}</Button>
      </div>
      {note && <div className="muted" role="status" style={{ fontSize: "var(--text-xs)" }}>{note}</div>}
      {clips.length > 1 && (
        <Segmented block label="Sortierung" value={sort} onChange={setSort}
          options={[{ value: "viral", label: "Nach Viralität" }, { value: "time", label: "Nach Zeit" }]} />
      )}
      {clips.length === 0 && (
        <div className="empty" style={{ padding: "var(--space-8) var(--space-3)" }}>
          <Sparkles />
          <div style={{ fontSize: "var(--text-sm)" }}>{analyzing ? "Highlights werden gesucht …" : "Noch keine Clips. Ziehe einen Bereich in der Timeline oder lass Highlights finden."}</div>
        </div>
      )}
      <AnimatePresence initial={false}>
        {shown.map((c) => (
          <motion.div key={c.id} layout {...m.list} className={`clip-item${selectedId === c.id ? " selected" : ""}`} data-testid="clip-item"
            onClick={() => { set({ selectedId: c.id, inPoint: c.start, outPoint: c.end }); seek(c.start); }}>
            <div className="row">
              <ViralityBadge score={c.virality} rank={rank.get(c.id)} info={c.virality_info} />
              <input className="title-input" defaultValue={c.title} onClick={(e) => e.stopPropagation()}
                onBlur={(e) => e.target.value !== c.title && onRename(c.id, e.target.value)} onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} aria-label="Clip-Titel" />
              <Button size="sm" icon variant="ghost" aria-label="Clip löschen" onClick={(e) => { e.stopPropagation(); onDelete(c.id); }}><Trash2 /></Button>
            </div>
            <div className="row subtle tnum" style={{ fontSize: "var(--text-xs)" }}>
              <span>{fmtTime(c.start, true)} – {fmtTime(c.end, true)}</span><span>·</span><span>{(c.end - c.start).toFixed(1)} s</span>
              <span className="spacer" />
              {c.origin === "auto" && <span className="badge accent"><Sparkles />Auto</span>}
            </div>
            <div className="score-bar" style={{ width: `${Math.max(2, c.virality)}%` }} />
            {c.reasons.filter((r) => r.startsWith("KI: ")).map((r) => <div key={r} className="muted" style={{ fontSize: "var(--text-xs)" }}>{r}</div>)}
            {factorsOf(c.virality_info).length > 0 ? (
              <button className="why-btn" title="Begründung anzeigen" onClick={(e) => { e.stopPropagation(); set({ selectedId: c.id, inPoint: c.start, outPoint: c.end }); onExplain?.(); }}>
                <ViralityWhy info={c.virality_info} />
              </button>
            )
              : c.reasons.length > 0 && <div className="chips">{c.reasons.map((r) => <span key={r} className="badge">{r}</span>)}</div>}
          </motion.div>
        ))}
      </AnimatePresence>
    </>
  );
}
