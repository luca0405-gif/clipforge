import { useQuery } from "@tanstack/react-query";
import { FileText, Search } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../../lib/api";
import { fmtTime } from "../../lib/format";
import type { Project } from "../../lib/types";
import { useEditor } from "./store";

export function TranscriptPanel({ project }: { project: Project }) {
  const tr = useQuery({ queryKey: ["transcript", project.id], queryFn: () => api.transcript(project.id), enabled: project.has_transcript, retry: false });
  const time = useEditor((s) => s.time);
  const seek = useEditor((s) => s.seek);
  const set = useEditor((s) => s.set);
  const [q, setQ] = useState("");
  const activeRef = useRef<HTMLDivElement>(null);
  const segs = useMemo(() => (tr.data?.segments ?? []).filter((s) => !q || s.text.toLowerCase().includes(q.toLowerCase())), [tr.data, q]);
  const activeIdx = segs.findIndex((s) => time >= s.start && time < s.end);
  useEffect(() => { if (!q) activeRef.current?.scrollIntoView({ block: "nearest", behavior: "smooth" }); }, [activeIdx, q]);

  if (!project.has_transcript)
    return <div className="empty"><FileText /><div style={{ fontSize: "var(--text-sm)" }}>Noch kein Transkript. Es entsteht bei der Analyse (Whisper).</div></div>;
  return (
    <>
      <div className="field"><Search /><input placeholder="Im Transkript suchen" value={q} onChange={(e) => setQ(e.target.value)} /></div>
      <div className="subtle" style={{ fontSize: "var(--text-2xs)" }}>Klick springt hin · Shift + Klick setzt den Auswahlbereich auf den Satz</div>
      <div className="col" style={{ gap: 2 }}>
        {segs.map((s, i) => (
          <div key={s.start} ref={i === activeIdx ? activeRef : undefined} className={`seg${i === activeIdx ? " active" : ""}`}
            onClick={(e) => { if (e.shiftKey) set({ inPoint: s.start, outPoint: s.end, selectedId: null }); seek(s.start); }}>
            <span className="ts mono">{fmtTime(s.start)}</span>{s.text}
          </div>
        ))}
      </div>
    </>
  );
}
