import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, RefreshCw, Sparkles, Wand2, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import { toast } from "../../components/toasts";
import { Button } from "../../components/ui";
import { ViralityBreakdown } from "../../components/Virality";
import { useMotion } from "../../design/motion";
import { api } from "../../lib/api";
import type { Clip, PostText, ViralityInfo } from "../../lib/types";

function CopyBtn({ text, label }: { text: string; label: string }) {
  const [done, setDone] = useState(false);
  return (
    <Button size="sm" icon variant="ghost" aria-label={`${label} kopieren`} disabled={!text}
      onClick={() => navigator.clipboard.writeText(text).then(() => { setDone(true); setTimeout(() => setDone(false), 1200); })}>
      <AnimatePresence mode="wait" initial={false}>
        <motion.span key={done ? "ok" : "copy"} initial={{ scale: 0.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} exit={{ scale: 0.6, opacity: 0 }} style={{ display: "inline-flex" }}>
          {done ? <Check /> : <Copy />}
        </motion.span>
      </AnimatePresence>
    </Button>
  );
}

const EMPTY: PostText = { title: "", description: "", hashtags: [], source: "manuell" };

export function UploadPanel({ clip }: { clip: Clip | null }) {
  const qc = useQueryClient();
  const m = useMotion();
  const [post, setPost] = useState<PostText>(EMPTY);
  const [tagDraft, setTagDraft] = useState("");
  useEffect(() => { setPost({ ...EMPTY, ...(clip?.post ?? {}) }); }, [clip?.id, clip?.post]);

  const invalidate = () => qc.invalidateQueries({ queryKey: ["clips", clip?.project_id] });
  const save = useMutation({
    mutationFn: (p: PostText) => api.updateClip(clip!.id, { post: { ...p, source: "manuell" } }),
    onSuccess: invalidate, onError: (e) => toast.error(e),
  });
  const gen = useMutation({
    mutationFn: (ai: boolean) => api.generatePost(clip!.id, ai),
    onSuccess: (c) => {
      invalidate();
      const p = c.post as PostText;
      if (p.note) toast.info("Lokal erzeugt", p.note);
      else toast.success(p.source === "claude" ? "Von Claude geschrieben" : "Texte erzeugt");
    },
    onError: (e) => toast.error(e),
  });

  if (!clip) {
    return <div className="empty subtle" style={{ padding: "var(--space-8) var(--space-3)" }}><Sparkles /><div style={{ fontSize: "var(--text-sm)" }}>Clip auswählen, um Viralität und Upload-Texte zu sehen.</div></div>;
  }
  const info = clip.virality_info as Clip["virality_info"];
  const tags = post.hashtags.map((h) => `#${h}`).join(" ");
  const full = [post.title, "", post.description, "", tags].join("\n").trim();
  const commit = (p: PostText) => { setPost(p); save.mutate(p); };

  return (
    <div className="col" style={{ gap: "var(--space-4)" }}>
      {"score" in info && <div className="opt-group" data-testid="virality-explain"><span className="eyebrow">Viralität – Begründung</span><ViralityBreakdown info={info as ViralityInfo} /></div>}

      <div className="opt-group">
        <div className="row">
          <span className="eyebrow grow">Upload-Texte</span>
          {post.source && <span className="badge">{post.source === "claude" ? "Claude" : post.source === "lokal" ? "Automatisch" : "Bearbeitet"}</span>}
        </div>
        <span className="label row">Titel <span className="subtle tnum" style={{ marginLeft: "auto" }}>{post.title.length}/70</span><CopyBtn text={post.title} label="Titel" /></span>
        <div className="field"><input value={post.title} maxLength={150} onChange={(e) => setPost({ ...post, title: e.target.value })} onBlur={() => commit(post)} aria-label="Titel" data-testid="post-title" /></div>
        <span className="label row">Beschreibung<span style={{ marginLeft: "auto" }} /><CopyBtn text={post.description} label="Beschreibung" /></span>
        <textarea className="textarea" value={post.description} onChange={(e) => setPost({ ...post, description: e.target.value })} onBlur={() => commit(post)} aria-label="Beschreibung" />
        <span className="label row">Hashtags<span style={{ marginLeft: "auto" }} /><CopyBtn text={tags} label="Hashtags" /></span>
        <motion.div layout className="chips">
          <AnimatePresence initial={false}>
            {post.hashtags.map((h) => (
              <motion.span key={h} layout className="badge hashtag" {...m.list}>#{h}
                <button aria-label={`${h} entfernen`} onClick={() => commit({ ...post, hashtags: post.hashtags.filter((x) => x !== h) })}><X size={12} /></button>
              </motion.span>
            ))}
          </AnimatePresence>
        </motion.div>
        <div className="field"><input value={tagDraft} placeholder="Hashtag hinzufügen + Enter" onChange={(e) => setTagDraft(e.target.value)}
          onKeyDown={(e) => {
            const v = tagDraft.replace(/[#\s]/g, "");
            if (e.key === "Enter" && v && !post.hashtags.includes(v)) { commit({ ...post, hashtags: [...post.hashtags, v] }); setTagDraft(""); }
          }} aria-label="Hashtag hinzufügen" /></div>
        <div className="row" style={{ flexWrap: "wrap" }}>
          <Button size="sm" variant="primary" onClick={() => gen.mutate(true)} disabled={gen.isPending}><Wand2 />{gen.isPending ? "Schreibt …" : "Neu schreiben"}</Button>
          <Button size="sm" onClick={() => gen.mutate(false)} disabled={gen.isPending} title="Ohne KI, nur aus Transkript und Metadaten"><RefreshCw />Lokal</Button>
          <span className="spacer" />
          <CopyBtn text={full} label="Alles" />
        </div>
      </div>
    </div>
  );
}
