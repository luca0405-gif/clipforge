import { useLayoutEffect, useRef, useState, type PointerEvent } from "react";
import { fmtCount, fmtDay, niceMax } from "../../lib/format";

const H = 190;
const PAD = { top: 22, right: 12, bottom: 24, left: 60 };

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(640);
  useLayoutEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(240, e.contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

function Grid({ max, w, y }: { max: number; w: number; y: (v: number) => number }) {
  return (
    <g className="chart-grid">
      {[0, max / 2, max].map((v) => (
        <g key={v}>
          <line x1={PAD.left} x2={w - PAD.right} y1={y(v)} y2={y(v)} />
          <text x={PAD.left - 8} y={y(v) + 4} textAnchor="end">{fmtCount(v)}</text>
        </g>
      ))}
    </g>
  );
}

function Tooltip({ x, w, title, value, note }: { x: number; w: number; title: string; value: string; note?: string }) {
  return (
    <div className="chart-tip glass strong" style={{ left: Math.min(Math.max(x, 80), w - 80) }}>
      <strong className="tnum">{value}</strong><span>{title}</span>{note && <span className="subtle">{note}</span>}
    </div>
  );
}

export type DayGain = { date: string; views: number; covers_days: number };

/** Neue Aufrufe pro Tag als Säulen. */
export function DailyChart({ data }: { data: DayGain[] }) {
  const [ref, w] = useWidth();
  const [hover, setHover] = useState<number | null>(null);
  const max = niceMax(Math.max(...data.map((d) => d.views)));
  const y = (v: number) => H - PAD.bottom - (v / max) * (H - PAD.top - PAD.bottom);
  const band = (w - PAD.left - PAD.right) / data.length;
  const bar = Math.min(24, Math.max(2, band - 2));
  const cx = (i: number) => PAD.left + band * (i + 0.5);
  const every = Math.ceil(data.length / Math.max(2, Math.floor((w - PAD.left) / 70)));
  const top = data.reduce((best, d, i) => (d.views > data[best].views ? i : best), 0);
  const h = hover != null ? data[hover] : null;
  return (
    <div className="chart" ref={ref} data-testid="daily-chart">
      <svg width={w} height={H} role="img" aria-label={`Neue Aufrufe pro Tag, höchster Wert ${fmtCount(data[top].views)} am ${fmtDay(data[top].date)}`} onPointerLeave={() => setHover(null)}>
        <Grid max={max} w={w} y={y} />
        {data.map((d, i) => {
          const r = Math.min(4, bar / 2, H - PAD.bottom - y(d.views));
          const x0 = cx(i) - bar / 2, yt = y(d.views), yb = H - PAD.bottom;
          return (
            <g key={d.date}>
              <path className={`chart-bar${hover != null && hover !== i ? " dim" : ""}`} d={`M${x0},${yb}V${yt + r}Q${x0},${yt} ${x0 + r},${yt}H${x0 + bar - r}Q${x0 + bar},${yt} ${x0 + bar},${yt + r}V${yb}Z`} />
              {i % every === 0 && <text className="chart-x" x={cx(i)} y={H - 6} textAnchor="middle">{fmtDay(d.date)}</text>}
              <rect x={PAD.left + band * i} y={0} width={band} height={H - PAD.bottom} fill="transparent" onPointerEnter={() => setHover(i)} onPointerDown={() => setHover(i)} />
            </g>
          );
        })}
        {hover == null && data[top].views > 0 && <text className="chart-label" x={cx(top)} y={y(data[top].views) - 7} textAnchor="middle">{fmtCount(data[top].views)}</text>}
      </svg>
      {h && <Tooltip x={cx(hover!)} w={w} value={`+${h.views.toLocaleString("de-DE")} Aufrufe`} title={fmtDay(h.date)} note={h.covers_days > 1 ? `Zuwachs aus ${h.covers_days} Tagen` : undefined} />}
    </div>
  );
}

export type Point = { at: string; views: number };

/** Gesamtaufrufe eines Videos über die Zeit. */
export function HistoryChart({ data }: { data: Point[] }) {
  const [ref, w] = useWidth();
  const [hover, setHover] = useState<number | null>(null);
  const t = data.map((d) => new Date(d.at).getTime());
  const max = niceMax(Math.max(...data.map((d) => d.views)));
  const span = Math.max(1, t[t.length - 1] - t[0]);
  const right = 20;
  const x = (i: number) => PAD.left + ((t[i] - t[0]) / span) * (w - PAD.left - right);
  const y = (v: number) => H - PAD.bottom - (v / max) * (H - PAD.top - PAD.bottom);
  const line = data.map((d, i) => `${i ? "L" : "M"}${x(i)},${y(d.views)}`).join("");
  const last = data.length - 1;
  const i = hover ?? last;
  const move = (e: PointerEvent<SVGSVGElement>) => {
    const px = e.clientX - e.currentTarget.getBoundingClientRect().left;
    setHover(t.reduce((best, _, k) => (Math.abs(x(k) - px) < Math.abs(x(best) - px) ? k : best), 0));
  };
  return (
    <div className="chart" ref={ref} data-testid="history-chart">
      <svg width={w} height={H} role="img" aria-label={`Verlauf der Aufrufe, zuletzt ${fmtCount(data[last].views)}`} onPointerMove={move} onPointerDown={move} onPointerLeave={() => setHover(null)}>
        <Grid max={max} w={w} y={y} />
        <path className="chart-area" d={`${line}L${x(last)},${y(0)}L${x(0)},${y(0)}Z`} />
        <path className="chart-line" d={line} />
        {hover != null && <line className="chart-cross" x1={x(i)} x2={x(i)} y1={PAD.top} y2={H - PAD.bottom} />}
        <circle className="chart-dot" cx={x(i)} cy={y(data[i].views)} r={5} />
        <text className="chart-x" x={PAD.left} y={H - 6}>{fmtDay(data[0].at)}</text>
        <text className="chart-x" x={w - right} y={H - 6} textAnchor="end">{fmtDay(data[last].at)}</text>
        {hover == null && <text className="chart-label" x={x(last)} y={y(data[last].views) - 10} textAnchor="end">{fmtCount(data[last].views)}</text>}
      </svg>
      {hover != null && <Tooltip x={x(i)} w={w} value={`${data[i].views.toLocaleString("de-DE")} Aufrufe`} title={new Date(data[i].at).toLocaleString("de-DE", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" })} />}
    </div>
  );
}
