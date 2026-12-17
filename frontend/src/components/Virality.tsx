import { Flame, Info, Minus, TrendingDown, TrendingUp } from "lucide-react";
import { motion } from "motion/react";
import { useMotion } from "../design/motion";
import type { ViralityFactor, ViralityInfo } from "../lib/types";

export const PART_LABELS: Record<string, string> = {
  audience: "Zuschauer-Signal", hook: "Hook (erste 3 s)", intensity: "Intensität", emotion: "Emotion & Lachen",
  peak: "Höhepunkt", payoff: "Payoff", length: "Länge", speech: "Sprechtempo",
};

export function viralTier(score: number): "hot" | "good" | "mid" | "low" {
  return score >= 75 ? "hot" : score >= 55 ? "good" : score >= 35 ? "mid" : "low";
}

/** Faktoren aus der Bewertung; ältere Bewertungen ohne Begründung werden aus den Teilwerten angenähert. */
export function factorsOf(info: Partial<ViralityInfo> | undefined): ViralityFactor[] {
  if (!info) return [];
  if (info.factors?.length) return info.factors;
  const parts = Object.entries(info.parts ?? {}) as [string, number][];
  if (!parts.length) return [];
  const w = 1 / parts.length;
  const total = parts.reduce((s, [, v]) => s + v * w, 0) || 1;
  return parts.map(([k, v]) => ({
    key: k, label: PART_LABELS[k] ?? k, value: v, weight: w, points: ((info.score ?? 0) * v * w) / total,
    max_points: 100 * w, detail: "", effect: (v >= 0.7 ? "pro" : v < 0.4 ? "con" : "neutral") as ViralityFactor["effect"],
  })).sort((a, b) => b.points - a.points);
}

/** Kompakter Score als Glas-Pille mit Flammen-Icon ab 75. Tooltip nennt die Treiber. */
export function ViralityBadge({ score, rank, info }: { score: number; rank?: number; info?: Partial<ViralityInfo> }) {
  const tier = viralTier(score);
  const why = info?.summary ? ` – ${info.summary}` : "";
  return (
    <span className={`viral-badge tier-${tier} tnum`} title={`Viralitäts-Score ${Math.round(score)} von 100${why}`} data-testid="virality" data-score={Math.round(score)}>
      {tier === "hot" && <Flame />}
      {rank != null && <span className="rank">#{rank}</span>}
      {Math.round(score)}
    </span>
  );
}

/** Kurzbegründung für Listen: die zwei stärksten Treiber mit Punkten und der größte Bremser. */
export function ViralityWhy({ info, max = 2 }: { info: Partial<ViralityInfo> | undefined; max?: number }) {
  const f = factorsOf(info);
  if (!f.length) return null;
  const pro = f.filter((x) => x.effect === "pro").slice(0, max);
  const top = pro.length ? pro : f.filter((x) => x.effect !== "missing").slice(0, 1);
  const con = f.filter((x) => x.effect === "con").sort((a, b) => b.weight * (1 - (b.value ?? 0)) - a.weight * (1 - (a.value ?? 0)))[0];
  return (
    <div className="viral-why" data-testid="virality-why">
      {top.map((x) => (
        <span key={x.key} className="why-chip pro" title={x.detail || x.label}><TrendingUp />{x.label}<b className="tnum">+{Math.round(x.points)}</b></span>
      ))}
      {con && <span className="why-chip con" title={con.detail || con.label}><TrendingDown />{con.label}</span>}
    </div>
  );
}

function FactorRow({ f }: { f: ViralityFactor }) {
  const m = useMotion();
  const missing = f.effect === "missing";
  const Icon = f.effect === "pro" ? TrendingUp : f.effect === "con" ? TrendingDown : f.effect === "missing" ? Info : Minus;
  return (
    <div className={`viral-factor ${f.effect}`} data-testid="virality-factor" data-key={f.key}>
      <span className="ico"><Icon /></span>
      <div className="col grow" style={{ gap: 3, minWidth: 0 }}>
        <div className="row" style={{ gap: 6 }}>
          <strong className="grow">{f.label}</strong>
          {!missing && <span className="weight tnum" title="Gewichtung im Score">{Math.round(f.weight * 100)} %</span>}
          <span className="pts tnum" title={missing ? "Signal fehlt – zählt nicht" : `${f.points.toFixed(1)} von max. ${f.max_points.toFixed(1)} Punkten`}>
            {missing ? "–" : `+${f.points.toFixed(1)}`}
          </span>
        </div>
        {!missing && (
          <div className="bar" title={`Messwert ${Math.round((f.value ?? 0) * 100)} %`}>
            <motion.div initial={{ scaleX: 0 }} animate={{ scaleX: f.value ?? 0 }} transition={m.transition} />
          </div>
        )}
        {f.detail && <span className="detail">{f.detail}</span>}
      </div>
    </div>
  );
}

/** Ring + Begründung: jeder Faktor mit Messwert, Gewichtung, Punkten am Score und Messdetail. */
export function ViralityBreakdown({ info, compact = false }: { info: ViralityInfo; compact?: boolean }) {
  const m = useMotion();
  const score = info.score ?? 0;
  const r = 30;
  const c = 2 * Math.PI * r;
  const factors = factorsOf(info);
  const shown = compact ? factors.filter((f) => f.effect !== "missing") : factors;
  return (
    <div className="viral-breakdown" data-testid="virality-breakdown">
      <div className={`viral-ring tier-${viralTier(score)}`}>
        <svg viewBox="0 0 72 72" aria-hidden>
          <circle cx="36" cy="36" r={r} className="track" />
          <motion.circle cx="36" cy="36" r={r} className="value" strokeDasharray={c}
            initial={{ strokeDashoffset: c }} animate={{ strokeDashoffset: c * (1 - score / 100) }} transition={m.transition} />
        </svg>
        <div className="num tnum">{Math.round(score)}<small>Viral</small></div>
      </div>
      <div className="col" style={{ gap: 4 }}>
        <strong style={{ fontSize: "var(--text-sm)" }}>Warum dieser Score?</strong>
        <span className="muted" style={{ fontSize: "var(--text-xs)" }}>{info.summary ?? "Gewichtete Summe der Signale unten."}</span>
      </div>
      <div className="viral-factors" style={{ gridColumn: "1 / -1" }}>
        {shown.map((f) => <FactorRow key={f.key} f={f} />)}
      </div>
      <span className="subtle" style={{ gridColumn: "1 / -1", fontSize: "var(--text-2xs)" }}>
        Punkte = Anteil am Score. Gewichte passen sich an, sobald genug echte Aufrufe zur Kalibrierung vorliegen.
      </span>
    </div>
  );
}
