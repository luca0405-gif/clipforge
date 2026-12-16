import { Flame } from "lucide-react";
import { motion } from "motion/react";
import { useMotion } from "../design/motion";
import type { ViralityInfo } from "../lib/types";

export const PART_LABELS: Record<string, string> = {
  audience: "Zuschauer-Signal", hook: "Hook (erste 3 s)", intensity: "Intensität", peak: "Höhepunkt",
  payoff: "Payoff", length: "Länge", speech: "Sprache",
};

export function viralTier(score: number): "hot" | "good" | "mid" | "low" {
  return score >= 75 ? "hot" : score >= 55 ? "good" : score >= 35 ? "mid" : "low";
}

/** Kompakter Score als Glas-Pille mit Flammen-Icon ab 75. */
export function ViralityBadge({ score, rank }: { score: number; rank?: number }) {
  const tier = viralTier(score);
  return (
    <span className={`viral-badge tier-${tier} tnum`} title={`Viralitäts-Score ${Math.round(score)} von 100`} data-testid="virality" data-score={Math.round(score)}>
      {tier === "hot" && <Flame />}
      {rank != null && <span className="rank">#{rank}</span>}
      {Math.round(score)}
    </span>
  );
}

/** Ring-Anzeige + Komponenten-Balken mit Federanimation. */
export function ViralityBreakdown({ info }: { info: ViralityInfo }) {
  const m = useMotion();
  const score = info.score ?? 0;
  const r = 30;
  const c = 2 * Math.PI * r;
  const parts = Object.entries(info.parts ?? {}).sort((a, b) => (b[1] ?? 0) - (a[1] ?? 0));
  return (
    <div className="viral-breakdown">
      <div className={`viral-ring tier-${viralTier(score)}`}>
        <svg viewBox="0 0 72 72" aria-hidden>
          <circle cx="36" cy="36" r={r} className="track" />
          <motion.circle cx="36" cy="36" r={r} className="value" strokeDasharray={c}
            initial={{ strokeDashoffset: c }} animate={{ strokeDashoffset: c * (1 - score / 100) }} transition={m.transition} />
        </svg>
        <div className="num tnum">{Math.round(score)}<small>Viral</small></div>
      </div>
      <div className="col grow" style={{ gap: 6 }}>
        {parts.map(([k, v]) => (
          <div key={k} className="viral-part">
            <span>{PART_LABELS[k] ?? k}</span>
            <div className="bar"><motion.div initial={{ scaleX: 0 }} animate={{ scaleX: v ?? 0 }} transition={m.transition} /></div>
          </div>
        ))}
      </div>
      {(info.strengths?.length > 0 || info.weaknesses?.length > 0) && (
        <div className="chips" style={{ gridColumn: "1 / -1" }}>
          {info.strengths.map((s) => <span key={s} className="badge viral-pro">{s}</span>)}
          {info.weaknesses.map((s) => <span key={s} className="badge viral-con">{s}</span>)}
        </div>
      )}
    </div>
  );
}
