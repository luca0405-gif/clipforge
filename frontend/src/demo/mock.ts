/**
 * Demo-Modus: simuliert das komplette Backend im Browser (fetch + WebSocket), damit sich die Oberfläche ohne
 * PC, ffmpeg und Python durchklicken lässt. Alle Daten sind Beispieldaten; Exporte liefern vorab gerenderte Clips.
 */
import type {
  CaptionText,
  Analysis, AudioData, Calibration, Clip, Export, Job, LiveSession, PostText, Project, Segment, Settings, SystemReport,
  ViralityFactor, ViralityInfo, Watch,
} from "../lib/types";
import captionStyles from "./caption-styles.json";
import { demoMedia } from "./urls";

type Ws = { onopen?: () => void; onmessage?: (e: { data: string }) => void; onclose?: () => void };
const sockets = new Set<Ws>();
const emit = (msg: unknown) => sockets.forEach((s) => s.onmessage?.({ data: JSON.stringify(msg) }));

let seed = 7;
const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
const id = () => Math.random().toString(16).slice(2, 14);
const now = (offsetMin = 0) => new Date(Date.now() - offsetMin * 60000).toISOString();
const clamp = (v: number, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const round = (v: number, d = 1) => Math.round(v * 10 ** d) / 10 ** d;

// ------------------------------------------------------------------------------------------- Beispielinhalte
const LINES = [
  "Okay Leute, jetzt wird es ernst", "Was war das denn gerade?!", "Nein nein nein, das kann nicht sein",
  "Der hat mich einfach durch die Wand gesehen", "Chat, habt ihr das gesehen?", "Das glaubt mir keiner",
  "Eins gegen drei, ich hab keine Chance", "Warte, warte, ich hab noch einen Schuss", "Ace! Das ist ein Ace!",
  "Ich zittere gerade wirklich", "Clip das bitte jemand", "Das war der krasseste Moment im ganzen Stream",
  "Wir machen weiter, Ranked wartet", "Danke für den Sub, Brudi", "Ich hab echt nicht damit gerechnet",
  "Und dann stand er plötzlich hinter mir", "Das ist komplett eskaliert", "Leute, wir sind Immortal!",
];
const PODCAST = [
  "Ich muss dir eine Geschichte erzählen", "Das war im Sommer in Barcelona", "Wir standen da um vier Uhr morgens",
  "Und dann kommt dieser Typ auf uns zu", "Ich schwöre, das ist wirklich passiert", "Du lügst doch",
  "Nein, ich hab sogar ein Foto davon", "Das ist die verrückteste Story, die ich je gehört hab",
  "Wie bist du da wieder rausgekommen?", "Ehrlich gesagt weiß ich das bis heute nicht", "Wir haben so gelacht",
  "Das schneiden wir auf jeden Fall raus", "Nein, das bleibt drin", "Schreibt in die Kommentare, was ihr denkt",
];

type ProjectData = { p: Project; clips: Clip[]; transcript: Segment[]; audio: AudioData; analysis: Analysis };
const db = {
  projects: new Map<string, ProjectData>(),
  exports: new Map<string, Export>(),
  jobs: new Map<string, Job>(),
  watches: new Map<string, Watch>(),
  live: new Map<string, LiveSession>(),
  captions: new Map<string, CaptionText>(),
  settings: {
    proxy_height: 480, export_max_height: 2160, cookies_file: "", cookies_from_browser: "", whisper_model: "auto",
    whisper_language: "", whisper_device: "auto", encoder: "auto", prefer_gpu: true, ai_metadata: "local",
    anthropic_api_key: "", watch_interval: 120, stats_interval_hours: 6, quality: "max", ffmpeg_path: "",
    ffprobe_path: "", twitch_downloader_path: "", cleanup_auto: true, keep_sources_days: 14, temp_max_age_hours: 24, storage_limit_gb: 0,
  } as Settings,
  lastCleanup: null as null | { at: string; freed_bytes: number; count: number },
  tempBytes: 1.84e9,
  calibration: {
    samples: 4, min_samples: 6, calibrated: false, correlation_before: null, correlation_after: null, updated_at: null,
    weights: { audience: 0.22, hook: 0.21, intensity: 0.16, emotion: 0.08, peak: 0.09, payoff: 0.09, length: 0.09, speech: 0.06 },
    default_weights: { audience: 0.22, hook: 0.21, intensity: 0.16, emotion: 0.08, peak: 0.09, payoff: 0.09, length: 0.09, speech: 0.06 },
  } as Calibration,
};

function transcriptFor(dur: number, lines: string[]): Segment[] {
  const segs: Segment[] = [];
  let t = 1.5;
  let i = 0;
  while (t < dur - 3) {
    const text = lines[i++ % lines.length];
    const words = text.split(" ");
    const wd = 0.32;
    const ws = words.map((w, k) => ({ start: round(t + k * wd, 2), end: round(t + (k + 1) * wd - 0.03, 2), word: w }));
    segs.push({ start: ws[0].start, end: ws[ws.length - 1].end, text, words: ws });
    t = ws[ws.length - 1].end + 0.6 + rnd() * 1.6;
  }
  return segs;
}

function curves(dur: number, peaks: number[]) {
  const n = Math.round(dur);
  const loud = Array.from({ length: n }, (_, s) => clamp(0.18 + 0.1 * Math.sin(s / 3) + 0.08 * rnd()
    + peaks.reduce((a, pk) => a + 0.75 * Math.exp(-((s - pk) ** 2) / 14), 0)));
  const chat = loud.map((v, s) => clamp(v * 0.8 + peaks.reduce((a, pk) => a + 0.4 * Math.exp(-((s - pk - 2) ** 2) / 9), 0) * 0.6));
  const score = loud.map((v, s) => round(clamp(0.6 * v + 0.4 * chat[s]), 3));
  const audio: AudioData = {
    peaks_per_sec: 25,
    peaks: Array.from({ length: n * 25 }, (_, k) => Math.round(clamp(loud[Math.floor(k / 25)] * (0.55 + 0.45 * Math.abs(Math.sin(k * 1.7))) + 0.05 * rnd()) * 100)),
    loudness: loud.map((v) => round(v, 3)),
  };
  return { audio, score, signals: { loudness: loud.map((v) => round(v, 3)), chat: chat.map((v) => round(v, 3)) } };
}

const FACTOR_LABEL: Record<string, string> = {
  audience: "Chat-Hype / Zuschauer", hook: "Hook (erste 3 s)", intensity: "Intensität", emotion: "Emotion / Lacher",
  peak: "Höhepunkt", payoff: "Payoff", length: "Länge", speech: "Tempo",
};
const pct = (v: number) => `${Math.round(v * 100)} %`;

/** Gleiche Logik wie das Backend (analysis/virality.finalize): Punkte je Faktor summieren sich zum Score. */
function virality(base: number, dur = 24): ViralityInfo {
  const parts: Record<string, number> = {
    audience: round(clamp(base + (rnd() - 0.5) * 0.3), 2), hook: round(clamp(base + (rnd() - 0.4) * 0.5), 2),
    intensity: round(clamp(base + (rnd() - 0.5) * 0.3), 2), emotion: round(clamp(base - 0.1 + rnd() * 0.4), 2),
    peak: round(clamp(base + 0.15), 2), payoff: round(clamp(base + (rnd() - 0.5) * 0.4), 2),
    length: round(clamp(dur >= 15 && dur <= 40 ? 1 : 0.7), 2), speech: round(clamp(0.5 + rnd() * 0.5), 2),
  };
  const laughs = Math.round(parts.emotion * 5), hype = Math.round(parts.emotion * 3);
  const details: Record<string, string> = {
    audience: `Chat-Aktivität erreicht ${pct(parts.audience)} des Stream-Maximums`,
    hook: `Erste 3 s erreichen ${pct(parts.hook)} des Spitzenwerts${parts.hook > 0.6 ? " – „Was?! Nein, nein, NEIN!“" : ""}`,
    intensity: `Stärkste 30 % des Clips bei ${pct(parts.intensity)} des Projekt-Spitzenwerts`,
    emotion: `${laughs} Lacher, ${hype} Hype-Wörter, ${Math.max(0, laughs - 2)} Ausrufe in ${Math.round(dur)} s`,
    peak: `Höhepunkt nach ${Math.round(dur * 0.62)} s mit ${pct(parts.peak)} des Projekt-Spitzenwerts`,
    payoff: `Höhepunkt bei ${Math.round(55 + rnd() * 20)} % der Cliplänge – ${parts.payoff >= 0.6 ? "gut: Aufbau davor, Auflösung danach" : "Auflösung kommt etwas spät"}`,
    length: `${Math.round(dur)} s lang (ideal 15–40 s)`,
    speech: `${(1.6 + parts.speech * 1.6).toFixed(1)} Wörter pro Sekunde`,
  };
  const w = db.calibration.weights;
  const wsum = Object.keys(parts).reduce((a, k) => a + (w[k] ?? 0), 0);
  const total = Object.entries(parts).reduce((a, [k, v]) => a + v * (w[k] ?? 0), 0) / wsum;
  const score = round(100 * clamp(total) ** 1.15, 1);
  const factors: ViralityFactor[] = Object.entries(parts).map(([k, v]) => {
    const eff = (w[k] ?? 0) / wsum;
    return { key: k, label: FACTOR_LABEL[k], value: v, weight: round(eff, 3), points: round(total ? (score * eff * v) / total : 0, 1),
      max_points: round(100 * eff, 1), detail: details[k], effect: (v >= 0.7 ? "pro" : v < 0.4 ? "con" : "neutral") as ViralityFactor["effect"] };
  }).sort((a, b) => b.points - a.points);
  const pro = factors.filter((f) => f.effect === "pro").slice(0, 2).map((f) => f.label);
  const con = factors.filter((f) => f.effect === "con").slice(0, 2).map((f) => f.label);
  const summary = (pro.length ? `Treiber: ${pro.join(" und ")}` : "Kein Faktor sticht heraus") + (con.length ? `; bremst: ${con.join(" und ")}` : "") + ".";
  const strengths = factors.filter((f) => f.effect === "pro").slice(0, 3).map((f) => f.label);
  const weaknesses = factors.filter((f) => f.effect === "con").map((f) => f.label);
  return { score, parts, strengths, weaknesses, factors, summary, details };
}

function post(title: string, game: string): PostText {
  return {
    title: `${title} 😳 #shorts`,
    description: `${title} – der Moment aus dem Stream, über den alle reden. Ganzer Stream auf Twitch.\n\nFolgen für mehr ${game}-Highlights!`,
    hashtags: [game.toLowerCase().replace(/\s/g, ""), "twitch", "highlights", "gaming", "fyp", "viral"],
    source: "lokal",
  };
}

const CLIP_TITLES: Record<string, string[]> = {
  stream: ["1 gegen 3 Clutch in letzter Sekunde", "Durch die Wand gesehen?!", "Der Ace, mit dem keiner gerechnet hat", "Chat eskaliert komplett", "Immortal erreicht – Reaktion"],
  podcast: ["Die verrückteste Story aus Barcelona", "„Du lügst doch“ – Lachflash", "Vier Uhr morgens, und dann …", "Das bleibt drin!", "Wie bist du da rausgekommen?"],
};

function makeProject(o: Partial<Project> & { video: "v1" | "v2"; kind: "stream" | "podcast"; analyzed: boolean; ageMin: number }): ProjectData {
  const dur = o.video === "v1" ? 90 : 120;
  const peaks = o.video === "v1" ? [22, 52, 77] : [18, 64, 99];
  const pid = o.id ?? id();
  const { audio, score, signals } = curves(dur, peaks);
  const transcript = transcriptFor(dur, o.kind === "stream" ? LINES : PODCAST);
  const titles = CLIP_TITLES[o.kind];
  const clips: Clip[] = !o.analyzed ? [] : peaks.flatMap((pk, i) => {
    const base = [0.78, 0.58, 0.66][i];
    const start = Math.max(0, pk - 9), end = Math.min(dur, pk + 12 + i * 3);
    const vi = virality(base, end - start);
    const extra = i === 0 && dur > 100 ? [] : [];
    return [{
      id: id(), project_id: pid, title: titles[i], start, end, origin: "auto" as const, score: round(base + 0.1, 3),
      reasons: ["Lautstärke-Peak", i !== 1 ? "Chat-Explosion" : "Szenenwechsel", "Viel Sprache"].slice(0, 2 + (i % 2)),
      virality: vi.score, virality_info: vi, post: post(titles[i], o.kind === "stream" ? "Valorant" : "Podcast"), settings: {}, waiting: false,
    }, ...extra];
  });
  if (o.analyzed) {
    const vi = virality(0.42, 11);
    clips.push({ id: id(), project_id: pid, title: titles[3], start: 33, end: 44, origin: "manual", score: 0.5, reasons: ["Manuell"],
      virality: vi.score, virality_info: vi, post: post(titles[3], o.kind === "stream" ? "Valorant" : "Podcast"), settings: {}, waiting: false });
  }
  const p: Project = {
    id: pid, url: o.url ?? "", platform: o.platform ?? "twitch", kind: "vod", source_id: id(), title: o.title ?? "Projekt",
    channel: o.channel ?? "", duration: dur, thumbnail: demoMedia.thumb(o.video), width: 1920, height: 1080, fps: 60,
    status: o.analyzed ? "analyzed" : o.status ?? "ready", error: null,
    meta: { chapters: o.kind === "stream" ? [{ start: 0, end: 40, title: "Warm-up" }, { start: 40, end: 90, title: "Ranked" }] : [] },
    has_proxy: true, has_transcript: o.analyzed, has_analysis: o.analyzed, created_at: now(o.ageMin),
  };
  demoMedia.register(pid, o.video);
  const analysis: Analysis = {
    score, signals, scenes: peaks.map((x) => x - 4),
    highlights: clips.filter((c) => c.origin === "auto").map((c) => ({ start: c.start, end: c.end, peak: (c.start + c.end) / 2, score: c.score, reasons: c.reasons, title: c.title })),
    chapters: p.meta.chapters ?? [],
  };
  return { p, clips, transcript, audio, analysis };
}

function seedData() {
  const a = makeProject({ video: "v1", kind: "stream", analyzed: true, ageMin: 95, title: "Ranked bis Immortal – Tag 12", channel: "nightowl_tv", platform: "twitch", url: "https://www.twitch.tv/videos/2318845112" });
  const b = makeProject({ video: "v2", kind: "podcast", analyzed: true, ageMin: 60 * 26, title: "Podcast #42 – Die verrückteste Story", channel: "Zwei Mikros", platform: "youtube", url: "https://www.youtube.com/watch?v=dQ9xample42" });
  const c = makeProject({ video: "v1", kind: "stream", analyzed: false, ageMin: 60 * 50, title: "Late-Night Chill Stream", channel: "nightowl_tv", platform: "twitch", url: "https://www.twitch.tv/videos/2311029934" });
  const e = makeProject({ video: "v2", kind: "stream", analyzed: true, ageMin: 60 * 24 * 18, title: "Turnier-Finale – Bo5 gegen Team Nova", channel: "nightowl_tv", platform: "twitch", url: "https://www.twitch.tv/videos/2290017733" });
  e.p.has_proxy = false;
  e.p.meta.source_removed_at = now(60 * 24 * 3);
  [a, b, c, e].forEach((d) => db.projects.set(d.p.id, d));
  // Unterbrochener Download (Verbindung weg) – lässt sich ab 58 % fortsetzen
  c.p.status = "error";
  c.p.has_proxy = false;
  c.p.error = { code: "NETWORK_ERROR", message: "Download bei 58 % unterbrochen – Verbindung verloren.", hint: "Mit „Fortsetzen“ geht es ab 58 % weiter, nichts wird doppelt geladen." };
  db.jobs.set("j-ingest-c", { id: "j-ingest-c", kind: "ingest", project_id: c.p.id, ref_id: c.p.id, status: "error", progress: 0.58, stage: "Fehler",
    error: c.p.error, result: {}, created_at: now(25) });
  // Bisherige Exporte mit echten Aufrufzahlen (Score-Feedback)
  const views = [184000, 23400, 61200, 9100];
  [a.clips[0], b.clips[0], a.clips[2], b.clips[1]].forEach((cl, i) => {
    const ex = makeExport(cl, { aspect: "9:16", captions: i % 2 ? "beast" : "glass" }, now(60 * (3 + i * 7)));
    ex.status = "done";
    ex.published = [{ platform: (["youtube", "tiktok", "instagram", "tiktok"] as const)[i], url: `https://www.${["youtube.com/shorts/", "tiktok.com/@nightowl/video/", "instagram.com/reel/", "tiktok.com/@zweimikros/video/"][i]}${id()}`, views: views[i], likes: Math.round(views[i] * 0.07), comments: Math.round(views[i] * 0.004), posted_at: now(60 * (20 + i * 10)), fetched_at: now(30) }];
    db.exports.set(ex.id, ex);
  });
  // Export, der beim Neustart des PCs abgebrochen wurde
  const broken = makeExport(a.clips[1], { aspect: "9:16", captions: "glass", resolution: "2160" }, now(12));
  broken.status = "error";
  broken.error = { code: "CANCELLED", message: "Export unterbrochen – der PC wurde neu gestartet.", hint: "Fortsetzen überspringt fertige Schritte (Gesichtserkennung, Transkript, Lautheit)." };
  broken.job_id = "j-render-broken";
  db.exports.set(broken.id, broken);
  db.jobs.set(broken.job_id, { id: broken.job_id, kind: "render", project_id: a.p.id, ref_id: broken.id, status: "error", progress: 0.64, stage: "Fehler",
    error: broken.error, result: {}, created_at: now(12) });
  const w: Watch = {
    id: id(), channel: "nightowl_tv", enabled: true, auto_export: true, top_n: 3, min_virality: 55,
    export_settings: { aspect: "9:16", layout: "track", captions: "glass", quality: "max" }, status: "live", is_live: true,
    live_title: "RANKED BIS IMMORTAL – Tag 13 | !socials", live_started_at: now(74), last_checked_at: now(1),
    last_vod_id: "2318845112", last_project_id: a.p.id, error: "", mode: "vod", clips_per_day: 1, tiktok_account_id: "", tiktok_handle: "", review: true, seen_clips: [],
  };
  db.watches.set(w.id, w);
}

function makeExport(c: Clip, s: Record<string, unknown>, created = now()): Export {
  const aspect = String(s.aspect ?? "9:16");
  const uhd = s.resolution === "2160";
  const [w, h] = { "9:16": uhd ? [2160, 3840] : [1080, 1920], "1:1": [1080, 1080], "4:5": [1080, 1350], "16:9": [1920, 1080] }[aspect] ?? [1080, 1920];
  const dur = round(c.end - c.start, 2);
  const file = s.captions === "beast" || s.captions === "comic" || s.captions === "bold" ? "export2" : "export1";
  const eid = id();
  demoMedia.registerExport(eid, file);
  return {
    id: eid, clip_id: c.id, project_id: c.project_id, project_title: db.projects.get(c.project_id)?.p.title, job_id: "",
    title: c.title, status: "queued", path: `C:\\Users\\Du\\ClipForge\\exports\\${eid}\\clip.mp4`, thumb_path: "x", srt_path: s.captions !== "none" ? "x" : "",
    aspect, virality: c.virality, virality_info: c.virality_info, published: [], width: w, height: h, duration: dur,
    size_bytes: Math.round(dur * (uhd ? 4.2e6 : 1.9e6)), settings: { ...s, range: [c.start, c.end], encoder: "h264_nvenc", fps: 60, loudness_pass: "2-pass" },
    error: null, created_at: created,
  };
}

// ------------------------------------------------------------------------------------------------- Jobs
function runJob(kind: Job["kind"], projectId: string, refId: string, stages: [number, string][], seconds: number, onDone: (j: Job) => Record<string, unknown> | void,
  resume?: Job) {
  const from = resume?.progress ?? 0;
  const job: Job = resume ?? { id: id(), kind, project_id: projectId, ref_id: refId, status: "queued", progress: 0, stage: "Wartet", error: null, result: {}, created_at: now() };
  Object.assign(job, { status: "queued", stage: resume ? "Wird fortgesetzt" : "Wartet", error: null });
  db.jobs.set(job.id, job);
  emit({ type: "job.created", job });
  const t0 = Date.now() + 400;
  setTimeout(() => {
    job.status = "running";
    emit({ type: "job.started", job });
    const tick = setInterval(() => {
      if (job.status === "cancelled") { clearInterval(tick); emit({ type: "job.finished", job }); return; }
      const p = clamp(from + (1 - from) * ((Date.now() - t0) / (seconds * 1000)));
      job.progress = round(p, 3);
      job.stage = (resume && p < from + 0.06 ? "Wird ab Zwischenstand fortgesetzt" : null) ?? [...stages].reverse().find(([at]) => p >= at)?.[1] ?? stages[0][1];
      if (p >= 1) {
        clearInterval(tick);
        job.status = "done";
        job.stage = "Fertig";
        job.result = onDone(job) ?? {};
        emit({ type: "job.finished", job });
      } else emit({ type: "job.progress", id: job.id, kind, project_id: projectId, ref_id: refId, progress: job.progress, stage: job.stage });
    }, 250);
  }, 400);
  return job;
}

function analyzeProject(d: ProjectData) {
  d.p.status = "analyzing";
  return runJob("analyze", d.p.id, d.p.id, [[0, "Audio wird analysiert"], [0.2, "Transkription (Whisper large-v3, GPU)"], [0.55, "Chat und Szenen werden ausgewertet"], [0.8, "Highlights werden nach Viralität bewertet"], [0.93, "Upload-Texte werden geschrieben"]], 7, () => {
    const fresh = makeProject({ id: d.p.id, video: demoMedia.videoOf(d.p.id), kind: d.p.platform === "youtube" ? "podcast" : "stream", analyzed: true, ageMin: 0, title: d.p.title, channel: d.p.channel, platform: d.p.platform, url: d.p.url });
    fresh.p.created_at = d.p.created_at;
    db.projects.set(d.p.id, fresh);
    return { highlights: fresh.clips.filter((c) => c.origin === "auto").length };
  });
}

const INGEST_STAGES: [number, string][] = [[0, "Metadaten werden geladen"], [0.15, "Beste SDR-Quelle wird gewählt (1080p60)"], [0.3, "Video wird geladen"], [0.75, "Vorschau-Proxy wird erstellt"], [0.9, "Wellenform wird berechnet"]];
const renderStages = (gpu: boolean, captions = true): [number, string][] => [[0, "Quelle wird vorbereitet"], [0.1, captions ? "Untertitel werden vorbereitet" : "Layout wird berechnet"], [0.22, "Lautheit wird gemessen (Pass 1)"], [0.32, gpu ? "Wird gerendert (NVENC p7, Zwei-Pass)" : "Wird gerendert (x264 slow)"], [0.92, "Vorschaubild"]];

function ingest(d: ProjectData, then: () => void, resume?: Job) {
  d.p.status = "ingesting";
  d.p.error = null;
  return runJob("ingest", d.p.id, d.p.id, INGEST_STAGES, 5, () => {
    d.p.has_proxy = true;
    d.p.status = d.p.has_analysis ? "analyzed" : "ready";
    delete d.p.meta.source_removed_at;
    then();
  }, resume);
}

function resumeExport(ex: Export): Job {
  if (ex.status !== "error" && ex.status !== "cancelled") throw new HttpError(409, "CONFLICT", "Nur fehlgeschlagene oder abgebrochene Exporte lassen sich fortsetzen.");
  const old = db.jobs.get(ex.job_id);
  ex.status = "running";
  ex.error = null;
  return runJob("render", ex.project_id, ex.id, renderStages(true), 5, () => { ex.status = "done"; return { path: ex.path }; }, old);
}

function storage() {
  const exports = [...db.exports.values()].filter((e) => e.status === "done").reduce((a, e) => a + e.size_bytes, 0);
  const sources = [...db.projects.values()].filter((d) => d.p.has_proxy).reduce((a, d) => a + d.p.duration * 0.9e6 * 40, 0);
  const oldSources = [...db.projects.values()].filter((d) => d.p.has_proxy && Date.now() - Date.parse(d.p.created_at) > 14 * 864e5).reduce((a, d) => a + d.p.duration * 0.9e6 * 40, 0);
  const u = { sources, analysis: 38.2e6, exports, cache: 212e6, live: 0, models: 3.09e9 };
  const reclaim = { temp: db.tempBytes, ...(oldSources ? { source: oldSources } : {}) };
  return { ...u, total: Object.values(u).reduce((a, b) => a + b, 0) + db.tempBytes, disk_free: 412e9, disk_total: 1e12,
    reclaimable: Object.values(reclaim).reduce((a, b) => a + b, 0), reclaimable_by_kind: reclaim,
    rules: { cleanup_auto: db.settings.cleanup_auto, keep_sources_days: db.settings.keep_sources_days, temp_max_age_hours: 24, storage_limit_gb: db.settings.storage_limit_gb },
    last_run: db.lastCleanup };
}

function cleanup(dry: boolean) {
  const items: { path: string; bytes: number; kind: string; reason: string }[] = db.tempBytes ? [
    { path: "projects/…/proxy.f137.mp4.part", bytes: db.tempBytes * 0.71, kind: "temp", reason: "Abgebrochener Download oder Zwischendatei" },
    { path: "exports/…/out.tmp.mp4", bytes: db.tempBytes * 0.22, kind: "temp", reason: "Render-Zwischenstand" },
    { path: "projects/…/transcript_resume.wav", bytes: db.tempBytes * 0.07, kind: "temp", reason: "Abgebrochener Download oder Zwischendatei" },
  ] : [];
  const keep = Number(db.settings.keep_sources_days);
  const old = [...db.projects.values()].filter((d) => keep > 0 && d.p.has_proxy && Date.now() - Date.parse(d.p.created_at) > keep * 864e5);
  old.forEach((d) => items.push({ path: `projects/${d.p.id}/proxy.mp4`, bytes: d.p.duration * 0.9e6 * 40, kind: "source", reason: `Quelle von „${d.p.title}“, länger als ${keep} Tage nicht benutzt` }));
  const freed = items.reduce((a, i) => a + i.bytes, 0);
  const byKind = items.reduce<Record<string, number>>((a, i) => ({ ...a, [i.kind]: (a[i.kind] ?? 0) + i.bytes }), {});
  if (!dry) old.forEach((d) => { d.p.has_proxy = false; d.p.meta.source_removed_at = now(); });
  if (!dry) { db.tempBytes = 0; db.lastCleanup = { at: now(), freed_bytes: freed, count: items.length }; }
  return { dry_run: dry, freed_bytes: freed, count: items.length, by_kind: byKind, items };
}

function createProject(url: string, auto: boolean): Project {
  const yt = /youtu/.test(url);
  const n = db.projects.size + 1;
  const d = makeProject({ video: yt ? "v2" : "v1", kind: yt ? "podcast" : "stream", analyzed: false, ageMin: 0, status: "ingesting",
    title: yt ? `YouTube-Video ${n}` : `Twitch-VOD ${n}`, channel: yt ? "Zwei Mikros" : "nightowl_tv", platform: yt ? "youtube" : "twitch", url });
  d.p.status = "ingesting";
  d.p.has_proxy = false;
  db.projects.set(d.p.id, d);
  ingest(d, () => { if (auto) setTimeout(() => analyzeProject(d), 300); });
  return d.p;
}

// ------------------------------------------------------------------------------------------------ Router
class HttpError extends Error {
  constructor(public status: number, public code: string, message: string, public hint = "") { super(message); }
}
const notInDemo = (what: string) => new HttpError(400, "DEMO", `${what} ist in der Demo nicht verfügbar.`, "Auf dem PC mit installiertem ClipForge funktioniert das.");

function getP(pid: string): ProjectData {
  const d = db.projects.get(pid);
  if (!d) throw new HttpError(404, "NOT_FOUND", "Projekt nicht gefunden.");
  return d;
}
function findClip(cid: string): [ProjectData, Clip] {
  for (const d of db.projects.values()) {
    const c = d.clips.find((x) => x.id === cid);
    if (c) return [d, c];
  }
  throw new HttpError(404, "NOT_FOUND", "Clip nicht gefunden.");
}

type Body = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
function route(method: string, path: string, q: URLSearchParams, body: Body): unknown {
  const seg = path.split("/").filter(Boolean);
  const [a, b, c] = seg;
  const M = method;

  if (a === "system") return {
    platform: "Windows 11 (Demo)", python: "3.13", cuda: true, encoders: ["h264_nvenc", "hevc_nvenc", "libx264"],
    binaries: [
      ["ffmpeg", "Schnitt, Render, Untertitel, Audioanalyse", true], ["ffprobe", "Medien-Metadaten", true],
      ["yt-dlp", "Download von YouTube und Twitch", true], ["deno", "JS-Runtime, die yt-dlp für YouTube benötigt", false],
      ["TwitchDownloaderCLI", "Twitch-Chat für Highlight-Erkennung", false], ["streamlink", "Live-Aufnahme", false],
    ].map(([name, purpose, req]) => ({ name: String(name), purpose: String(purpose), required: !!req, found: true, path: `C:\\Tools\\${name}.exe`, version: "Demo", hint: "" })),
  } satisfies SystemReport;
  if (a === "settings") {
    if (M === "PUT") Object.assign(db.settings, body);
    return db.settings;
  }
  if (a === "caption-styles") return captionStyles;
  if (a === "jobs" && !b) return [...db.jobs.values()].reverse().filter((j) => q.get("active") !== "true" || j.status === "running" || j.status === "queued").slice(0, 30);
  if (a === "storage" && !b) return storage();
  if (a === "storage" && b === "cleanup") return cleanup(q.get("dry_run") === "true");
  if (a === "jobs" && c === "resume") {
    const j = db.jobs.get(b);
    if (!j) throw new HttpError(404, "NOT_FOUND", "Job nicht gefunden.");
    if (j.status !== "error" && j.status !== "cancelled") throw new HttpError(409, "CONFLICT", "Nur fehlgeschlagene oder abgebrochene Jobs lassen sich fortsetzen.");
    if (j.kind === "render") return resumeExport(db.exports.get(j.ref_id)!);
    const d = getP(j.project_id);
    if (j.kind === "ingest") return ingest(d, () => { if (!d.p.has_analysis) setTimeout(() => analyzeProject(d), 300); }, j);
    return analyzeProject(d);
  }
  if (a === "jobs" && c === "cancel") {
    const j = db.jobs.get(b);
    if (j) j.status = "cancelled";
    return { cancelled: !!j };
  }

  if (a === "projects" && !b) {
    if (M === "POST") return createProject(String(body.url ?? ""), body.auto_analyze !== false);
    return [...db.projects.values()].sort((x, y) => y.p.created_at.localeCompare(x.p.created_at)).map((d) => ({ ...d.p, clip_count: d.clips.length }));
  }
  if (a === "projects" && b) {
    const d = getP(b);
    if (!c) {
      if (M === "DELETE") { db.projects.delete(b); return undefined; }
      return d.p;
    }
    if (c === "clips") {
      if (M === "POST") {
        const vi = virality(0.35 + rnd() * 0.4, body.end - body.start);
        const clip: Clip = { id: id(), project_id: b, title: body.title, start: body.start, end: body.end, origin: "manual", score: 0.5, reasons: ["Manuell"], virality: vi.score, virality_info: vi, post: post(body.title, "Valorant"), settings: {}, waiting: false };
        d.clips.push(clip);
        return clip;
      }
      return [...d.clips].sort((x, y) => y.virality - x.virality);
    }
    if (c === "audio") return d.audio;
    if (c === "transcript") return { language: "de", model: "large-v3", segments: d.transcript };
    if (c === "analysis") return d.analysis;
    if (c === "analyze") return analyzeProject(d);
    if (c === "retry") {
      const failed = [...db.jobs.values()].find((j) => j.project_id === d.p.id && j.kind === "ingest" && (j.status === "error" || j.status === "cancelled"));
      if (!d.p.has_proxy) return ingest(d, () => { if (!d.p.has_analysis) setTimeout(() => analyzeProject(d), 300); }, failed);
      return analyzeProject(d);
    }
    if (c === "restore-media") {
      if (d.p.has_proxy) throw new HttpError(409, "CONFLICT", "Die Arbeitskopie ist vorhanden.");
      return ingest(d, () => {});
    }
    if (c === "rescore") { d.clips.forEach((x) => { const vi = virality(x.virality / 100, x.end - x.start); x.virality = vi.score; x.virality_info = vi; }); return d.clips; }
    if (c === "facecam") return { facecam: { x: 0.72, y: 0.04, w: 0.25, h: 0.3 }, coverage: 0.94, detector: "MediaPipe" };
  }

  if (a === "clips" && b) {
    const [d, clip] = findClip(b);
    if (!c) {
      if (M === "DELETE") { d.clips = d.clips.filter((x) => x.id !== b); return undefined; }
      if (M === "PATCH") { Object.assign(clip, body); return clip; }
      return clip;
    }
    if (c === "post") {
      const ai = q.get("ai") === "true";
      const hooks = ["Niemand hat damit gerechnet 😳", "Chat ist komplett eskaliert", "Das musst du gesehen haben", "Der Moment des Jahres?"];
      clip.post = { ...post(clip.title, "Valorant"), title: `${hooks[Math.floor(rnd() * hooks.length)]} – ${clip.title}`, source: ai ? "Claude (Demo)" : "lokal" };
      return clip;
    }
    if (c === "captions") {
      const key = clip.id;
      if (M === "DELETE") { db.captions.delete(key); return undefined; }
      if (M === "PUT") {
        const segs = (body.segments as { words: { start: number; end: number; word: string; p?: number }[] }[]).map((s) => {
          const words = s.words.filter((w) => w.word.trim());
          return { start: words[0]?.start ?? 0, end: words.at(-1)?.end ?? 0, text: words.map((w) => w.word.trim()).join(" "), words };
        }).filter((s) => s.words.length);
        const v = { start: clip.start, end: clip.end, edited: true, segments: segs };
        db.captions.set(key, v);
        return v;
      }
      if (seg[3] === "prepare") {
        return runJob("captions", d.p.id, key, [[0, "Untertitel werden genau erkannt"]], 3, () => {
          const segs = d.transcript.filter((s) => s.end > clip.start && s.start < clip.end).map((s) => ({
            ...s, words: s.words.map((w, i) => ({ ...w, p: i % 7 === 3 ? 0.42 : 0.93 })),
          }));
          db.captions.set(key, { start: clip.start, end: clip.end, edited: false, segments: segs });
          return { clip_id: key };
        });
      }
      return db.captions.get(key) ?? { start: clip.start, end: clip.end, edited: false, segments: null };
    }
    if (c === "export") {
      const ex = makeExport(clip, body);
      db.exports.set(ex.id, ex);
      clip.settings = body;
      const gpu = body.encoder_mode !== "cpu";
      const job = runJob("render", d.p.id, ex.id, renderStages(gpu, body.captions !== "none"), body.quality === "fast" ? 5 : 8, () => {
        ex.status = "done";
        return { path: ex.path };
      });
      ex.job_id = job.id;
      ex.status = "running";
      return ex;
    }
  }

  if (a === "exports" && !b) {
    const list = [...db.exports.values()].filter((e) => !q.get("project_id") || e.project_id === q.get("project_id"));
    return q.get("sort") === "time" ? list.sort((x, y) => y.created_at.localeCompare(x.created_at)) : list.sort((x, y) => y.virality - x.virality || y.created_at.localeCompare(x.created_at));
  }
  if (a === "exports" && b) {
    const ex = db.exports.get(b);
    if (!ex) throw new HttpError(404, "NOT_FOUND", "Export nicht gefunden.");
    if (!c && M === "DELETE") { db.exports.delete(b); return undefined; }
    if (c === "resume") return resumeExport(ex);
    if (c === "open-folder") throw notInDemo("Ordner öffnen");
    if (c === "published") {
      if (M === "DELETE") ex.published = ex.published.filter((p) => p.url !== q.get("url"));
      else {
        const url = String(body.url);
        const platform = /tiktok/.test(url) ? "tiktok" : /instagram/.test(url) ? "instagram" : "youtube";
        ex.published.push({ platform, url, views: Math.round(2000 + rnd() * 90000), likes: null, comments: null, posted_at: now(), fetched_at: now() });
        db.calibration.samples += 1;
      }
      return ex;
    }
    if (c === "stats") { ex.published.forEach((p) => { p.views = Math.round((p.views ?? 1000) * (1.05 + rnd() * 0.4)); p.fetched_at = now(); }); return ex; }
  }
  if (a === "tiktok") {
    if (b === "overview") {
      const none = { views: null, likes: null, comments: null, shares: null, saves: null };
      return { accounts: [], totals: { ...none, views_24h: null, views_7d: null, videos: 0, engagement: null }, daily: [], videos: [], tracking_since: null, synced_at: null };
    }
    if (b === "drafts") return [];
    if (b === "phone" && M === "GET") return { enabled: false, topic: "", server: "", link: "", qr: "" };
    throw notInDemo("TikTok verbinden");
  }
  if (a === "feedback") {
    if (b === "calibrate" || b === "refresh") {
      if (db.calibration.samples >= db.calibration.min_samples) {
        Object.assign(db.calibration, {
          calibrated: true, correlation_before: 0.41, correlation_after: 0.68, updated_at: now(),
          weights: { audience: 0.29, hook: 0.27, intensity: 0.15, peak: 0.08, payoff: 0.09, length: 0.07, speech: 0.05 },
        });
      }
      return { ...db.calibration, refreshed: [...db.exports.values()].reduce((n, e) => n + e.published.length, 0) };
    }
    return { ...db.calibration, samples_now: db.calibration.samples };
  }

  if (a === "waiting") return [];
  if (a === "watches" && !b) {
    if (M === "POST") {
      const w: Watch = { id: id(), channel: String(body.channel).replace(/.*twitch\.tv\//, ""), enabled: true, auto_export: !!body.auto_export, top_n: body.top_n ?? 3,
        min_virality: body.min_virality ?? 55, export_settings: body.export_settings ?? {}, status: "idle", is_live: false, live_title: "", live_started_at: null,
        last_checked_at: now(), last_vod_id: "", last_project_id: "", error: "",
        mode: body.mode ?? "vod", clips_per_day: body.clips_per_day ?? 1, tiktok_account_id: "", tiktok_handle: "", review: true, seen_clips: [] };
      db.watches.set(w.id, w);
      return w;
    }
    return [...db.watches.values()];
  }
  if (a === "watches" && b) {
    const w = db.watches.get(b);
    if (!w) throw new HttpError(404, "NOT_FOUND", "Kanal nicht gefunden.");
    if (M === "DELETE") { db.watches.delete(b); return undefined; }
    if (M === "PATCH") { Object.assign(w, body); return w; }
    if (c === "check") { w.last_checked_at = now(); return w; }
    if (c === "process-latest") {
      const p = createProject(`https://www.twitch.tv/videos/${Math.floor(rnd() * 1e9)}`, true);
      p.title = `Letztes VOD von ${w.channel}`;
      w.last_project_id = p.id;
      return { project_id: p.id, vod: { id: p.source_id, title: p.title } };
    }
  }

  if (a === "live" && !b) {
    if (M === "POST") {
      const s: LiveSession = { id: id(), url: body.url, platform: "twitch", channel: String(body.url).replace(/.*twitch\.tv\//, ""), buffer_minutes: body.buffer_minutes, running: true, error: "", buffered_seconds: 0, started_at: Date.now() / 1000, clips: [] };
      db.live.set(s.id, s);
      return s;
    }
    db.live.forEach((s) => { s.buffered_seconds = Math.min(s.buffer_minutes * 60, Date.now() / 1000 - s.started_at); });
    return [...db.live.values()];
  }
  if (a === "live" && b) {
    const s = db.live.get(b);
    if (!s) throw new HttpError(404, "NOT_FOUND", "Aufnahme nicht gefunden.");
    if (M === "DELETE") { db.live.delete(b); return undefined; }
    if (c === "clip") {
      const p = createProject(s.url, true);
      p.title = `Live-Clip ${s.channel} (letzte ${body.seconds} s)`;
      s.clips.push(p.id);
      return p;
    }
  }
  throw new HttpError(404, "NOT_FOUND", `Unbekannter Endpunkt ${method} /api/${path}`);
}

// --------------------------------------------------------------------------------------------- Installation
export function installDemo() {
  seedData();
  // Der Artifact-Viewer setzt data-theme="dark|light" am Wurzelelement; ClipForge nutzt data-theme für Apple/Xiaomi.
  const root = document.documentElement;
  let theme = root.dataset.theme === "xiaomi" ? "xiaomi" : "apple";
  new MutationObserver(() => {
    const v = root.dataset.theme;
    if (v === "apple" || v === "xiaomi") theme = v;
    else if (v) {
      root.dataset.mode = v === "light" ? "light" : "dark";
      root.dataset.theme = theme;
    }
  }).observe(root, { attributes: true, attributeFilter: ["data-theme"] });
  const realFetch = window.fetch.bind(window);
  window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const m = url.match(/\/api\/([^?]*)(?:\?(.*))?$/);
    if (!m) return realFetch(input, init);
    await new Promise((r) => setTimeout(r, 120 + Math.random() * 180));
    const method = (init?.method ?? "GET").toUpperCase();
    let body: Body = {};
    try { body = init?.body ? JSON.parse(String(init.body)) : {}; } catch { /* leer */ }
    try {
      const data = route(method, m[1], new URLSearchParams(m[2] ?? ""), body);
      if (data === undefined) return new Response(null, { status: 204 });
      return new Response(JSON.stringify(data), { status: 200, headers: { "Content-Type": "application/json" } });
    } catch (e) {
      const err = e instanceof HttpError ? e : new HttpError(500, "DEMO_ERROR", String(e));
      return new Response(JSON.stringify({ error: { code: err.code, message: err.message, hint: err.hint } }), { status: err.status, headers: { "Content-Type": "application/json" } });
    }
  };
  // WebSocket für Live-Fortschritt
  class DemoSocket implements Ws {
    onopen?: () => void;
    onmessage?: (e: { data: string }) => void;
    onclose?: () => void;
    constructor() {
      sockets.add(this);
      setTimeout(() => this.onopen?.(), 50);
    }
    close() { sockets.delete(this); }
    send() {}
  }
  (window as unknown as { WebSocket: unknown }).WebSocket = DemoSocket;
}
