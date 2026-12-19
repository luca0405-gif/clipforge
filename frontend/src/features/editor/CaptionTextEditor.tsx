import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, RotateCcw, ScanText } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { toast } from "../../components/toasts";
import { Button, Progress } from "../../components/ui";
import { api } from "../../lib/api";
import { fmtTime } from "../../lib/format";
import { useJobs } from "../../lib/live";
import type { CaptionText, Clip } from "../../lib/types";
import { useEditor } from "./store";

type Segs = NonNullable<CaptionText["segments"]>;
const UNSURE = 0.6;

/**
 * Untertitel-Text des Clips prüfen und korrigieren.
 * „Prüfen“ erkennt den Clip mit dem genauesten Whisper-Modell neu; danach lässt sich jedes Wort ändern oder löschen
 * (leeres Feld). Die Zeiten bleiben erhalten. Unsichere Wörter sind markiert. Der Export nutzt genau diesen Text.
 */
export function CaptionTextEditor({ clip }: { clip: Clip }) {
  const qc = useQueryClient();
  const seek = useEditor((s) => s.seek);
  const time = useEditor((s) => s.time);
  const cap = useQuery({ queryKey: ["captions", clip.id, clip.start, clip.end], queryFn: () => api.captions(clip.id) });
  const job = useJobs((s) => Object.values(s.jobs).filter((j) => j.kind === "captions" && j.ref_id === clip.id)
    .sort((a, b) => (a.created_at < b.created_at ? 1 : -1))[0]);
  const running = job && (job.status === "queued" || job.status === "running");
  const [draft, setDraft] = useState<Segs | null>(null);
  useEffect(() => setDraft(cap.data?.segments ? structuredClone(cap.data.segments) : null), [cap.data]);
  useEffect(() => { if (job?.status === "done") qc.invalidateQueries({ queryKey: ["captions", clip.id] }); }, [job?.status, clip.id, qc]);
  const dirty = useMemo(() => JSON.stringify(draft) !== JSON.stringify(cap.data?.segments ?? null), [draft, cap.data]);

  const prepare = useMutation({ mutationFn: () => api.prepareCaptions(clip.id), onSuccess: (j) => useJobs.getState().upsert(j), onError: (e) => toast.error(e) });
  const save = useMutation({
    mutationFn: () => api.saveCaptions(clip.id, draft ?? []),
    onSuccess: (d) => { qc.setQueryData(["captions", clip.id, clip.start, clip.end], d); toast.success("Untertitel gespeichert", "Der nächste Export nutzt diesen Text."); },
    onError: (e) => toast.error(e),
  });
  const reset = useMutation({ mutationFn: () => api.resetCaptions(clip.id), onSuccess: () => qc.invalidateQueries({ queryKey: ["captions", clip.id] }) });

  const setWord = (si: number, wi: number, word: string) =>
    setDraft((d) => d && d.map((s, i) => (i !== si ? s : { ...s, words: s.words.map((w, j) => (j !== wi ? w : { ...w, word: word.trim() ? ` ${word.trimStart()}` : "" })) })));
  const unsure = (draft ?? []).reduce((n, s) => n + s.words.filter((w) => (w.p ?? 1) < UNSURE).length, 0);

  return (
    <div className="opt-group" data-testid="caption-text">
      <span className="eyebrow">Untertitel-Text</span>
      {!cap.data?.segments && !running && (
        <>
          <span className="subtle" style={{ fontSize: "var(--text-xs)" }}>
            Erkennt den Clip mit dem genauesten Modell neu. Danach kannst du jedes Wort prüfen und korrigieren, bevor du exportierst.
          </span>
          <Button size="sm" onClick={() => prepare.mutate()} disabled={prepare.isPending} data-testid="caption-prepare"><ScanText />Text prüfen & bearbeiten</Button>
        </>
      )}
      {running && (
        <div className="col" style={{ gap: 6 }}>
          <span className="subtle" style={{ fontSize: "var(--text-xs)" }}>{job.stage || "Wird erkannt …"}</span>
          <Progress value={job.progress} indeterminate={job.progress < 0.03} />
        </div>
      )}
      {draft && !running && (
        <>
          <span className="subtle" style={{ fontSize: "var(--text-2xs)" }}>
            Wort anklicken und tippen · Leerzeichen = Wort einfügen · leer = löschen · {unsure ? <span className="word-unsure-hint">{unsure} unsichere Wörter markiert</span> : "alle Wörter sicher erkannt"}
            {cap.data?.edited && " · bearbeitet"}
          </span>
          <div className="cap-words">
            {draft.map((s, si) => (
              <div key={`${s.start}-${si}`} className="cap-line">
                <button className="ts mono" onClick={() => seek(s.start)} title="Hier abspielen">{fmtTime(Math.max(0, s.start - clip.start))}</button>
                {s.words.map((w, wi) => {
                  const active = time >= w.start && time < w.end;
                  const cls = `cap-word${(w.p ?? 1) < UNSURE ? " unsure" : ""}${active ? " active" : ""}${!w.word.trim() ? " deleted" : ""}`;
                  return (
                    <input key={wi} className={cls} value={w.word.replace(/^ /, "")} size={Math.max(2, w.word.trim().length)}
                      aria-label={`Wort ${wi + 1}`} onFocus={() => seek(w.start)}
                      onChange={(e) => setWord(si, wi, e.target.value)} />
                  );
                })}
              </div>
            ))}
          </div>
          <div className="row">
            <Button size="sm" variant="primary" onClick={() => save.mutate()} disabled={!dirty || save.isPending} data-testid="caption-save"><Check />Speichern</Button>
            <Button size="sm" onClick={() => { if (!dirty || window.confirm("Änderungen verwerfen und neu erkennen?")) prepare.mutate(); }}><RotateCcw />Neu erkennen</Button>
            {cap.data?.edited && <Button size="sm" variant="ghost" onClick={() => reset.mutate()}>Zurücksetzen</Button>}
          </div>
        </>
      )}
    </div>
  );
}
