/**
 * Demo-Modus: simuliert das komplette Backend im Browser (fetch + WebSocket), damit sich die Oberfläche ohne
 * PC, ffmpeg und Python durchklicken lässt. Alle Daten sind Beispieldaten; Exporte liefern vorab gerenderte Clips.
 */
import type {
  Analysis, AudioData, Calibration, Clip, Export, Job, LiveSession, PostText, Project, Segment, Settings, SystemReport,
  ViralityInfo, Watch,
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
const STRENGTHS = ["Starker Einstieg", "Großer Höhepunkt", "Klarer Payoff", "Ideale Länge", "Chat eskaliert", "Viel Sprache"];
const WEAK = ["Schwacher Einstieg", "Etwas lang", "Wenig Sprache", "Kein klarer Payoff"];

type ProjectData = { p: Project; clips: Clip[]; transcript: Segment[]; audio: AudioData; analysis: Analysis };
const db = {
  projects: new Map<string, ProjectData>(),
  exports: new Map<string, Export>(),
  jobs: new Map<string, Job>(),
  watches: new Map<string, Watch>(),
  live: new Map<string, LiveSession>(),
  settings: {
    proxy_height: 480, export_max_height: 2160, cookies_file: "", cookies_from_browser: "", whisper_model: "auto",
    whisper_language: "", whisper_device: "auto", encoder: "auto", prefer_gpu: true, ai_metadata: "local",
    anthropic_api_key: "", watch_interval: 120, stats_interval_hours: 6, quality: "max", ffmpeg_path: "",
    ffprobe_path: "", twitch_downloader_path: "",
  } as Settings,
  calibration: {
    samples: 4, min_samples: 6, calibrated: false, correlation_before: null, correlation_after: null, updated_at: null,
    weights: { audience: 0.24, hook: 0.22, intensity: 0.18, peak: 0.1, payoff: 0.1, length: 0.1, speech: 0.06 },
    default_weights: { audience: 0.24, hook: 0.22, intensity: 0.18, peak: 0.1, payoff: 0.1, length: 0.1, speech: 0.06 },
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

function virality(base: number): ViralityInfo {
  const parts = {
    audience: round(clamp(base + (rnd() - 0.5) * 0.3), 2), hook: round(clamp(base + (rnd() - 0.4) * 0.5), 2),
    intensity: round(clamp(base + (rnd() - 0.5) * 0.3), 2), peak: round(clamp(base + 0.15), 2),
    payoff: round(clamp(base + (rnd() - 0.5) * 0.4), 2), length: round(clamp(0.7 + rnd() * 0.3), 2),
    speech: round(clamp(0.5 + rnd() * 0.5), 2),
  };
  const w = db.calibration.weights;
  const score = round(Object.entries(parts).reduce((a, [k, v]) => a + v * (w[k] ?? 0), 0) * 100, 1);
  const strengths = STRENGTHS.filter(() => rnd() > 0.55).slice(0, 3);
  const weaknesses = parts.hook < 0.45 ? ["Schwacher Einstieg"] : score < 50 ? [WEAK[1 + Math.floor(rnd() * 3)]] : [];
  return { score, parts, strengths: strengths.length ? strengths : ["Großer Höhepunkt"], weaknesses };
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
    const vi = virality(base);
    const start = Math.max(0, pk - 9), end = Math.min(dur, pk + 12 + i * 3);
    const extra = i === 0 && dur > 100 ? [] : [];
    return [{
      id: id(), project_id: pid, title: titles[i], start, end, origin: "auto" as const, score: round(base + 0.1, 3),
      reasons: ["Lautstärke-Peak", i !== 1 ? "Chat-Explosion" : "Szenenwechsel", "Viel Sprache"].slice(0, 2 + (i % 2)),
      virality: vi.score, virality_info: vi, post: post(titles[i], o.kind === "stream" ? "Valorant" : "Podcast"), settings: {},
    }, ...extra];
  });
  if (o.analyzed) {
    const vi = virality(0.42);
    clips.push({ id: id(), project_id: pid, title: titles[3], start: 33, end: 44, origin: "manual", score: 0.5, reasons: ["Manuell"],
      virality: vi.score, virality_info: vi, post: post(titles[3], o.kind === "stream" ? "Valorant" : "Podcast"), settings: {} });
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
  [a, b, c].forEach((d) => db.projects.set(d.p.id, d));
  // Bisherige Exporte mit echten Aufrufzahlen (Score-Feedback)
  const views = [184000, 23400, 61200, 9100];
  [a.clips[0], b.clips[0], a.clips[2], b.clips[1]].forEach((cl, i) => {
    const ex = makeExport(cl, { aspect: "9:16", captions: i % 2 ? "beast" : "glass" }, now(60 * (3 + i * 7)));
    ex.status = "done";
    ex.published = [{ platform: (["youtube", "tiktok", "instagram", "tiktok"] as const)[i], url: `https://www.${["youtube.com/shorts/", "tiktok.com/@nightowl/video/", "instagram.com/reel/", "tiktok.com/@zweimikros/video/"][i]}${id()}`, views: views[i], likes: Math.round(views[i] * 0.07), comments: Math.round(views[i] * 0.004), posted_at: now(60 * (20 + i * 10)), fetched_at: now(30) }];
    db.exports.set(ex.id, ex);
  });
  const w: Watch = {
    id: id(), channel: "nightowl_tv", enabled: true, auto_export: true, top_n: 3, min_virality: 55,
    export_settings: { aspect: "9:16", layout: "track", captions: "glass", quality: "max" }, status: "live", is_live: true,
    live_title: "RANKED BIS IMMORTAL – Tag 13 | !socials", live_started_at: now(74), last_checked_at: now(1),
    last_vod_id: "2318845112", last_project_id: a.p.id, error: "",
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
function runJob(kind: Job["kind"], projectId: string, refId: string, stages: [number, string][], seconds: number, onDone: (j: Job) => Record<string, unknown> | void) {
  const job: Job = { id: id(), kind, project_id: projectId, ref_id: refId, status: "queued", progress: 0, stage: "Wartet", error: null, result: {}, created_at: now() };
  db.jobs.set(job.id, job);
  emit({ type: "job.created", job });
  const t0 = Date.now() + 400;
  setTimeout(() => {
    job.status = "running";
    emit({ type: "job.started", job });
    const tick = setInterval(() => {
      if (job.status === "cancelled") { clearInterval(tick); emit({ type: "job.finished", job }); return; }
      const p = clamp((Date.now() - t0) / (seconds * 1000));
      job.progress = round(p, 3);
      job.stage = [...stages].reverse().find(([at]) => p >= at)?.[1] ?? stages[0][1];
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

function createProject(url: string, auto: boolean): Project {
  const yt = /youtu/.test(url);
  const n = db.projects.size + 1;
  const d = makeProject({ video: yt ? "v2" : "v1", kind: yt ? "podcast" : "stream", analyzed: false, ageMin: 0, status: "ingesting",
    title: yt ? `YouTube-Video ${n}` : `Twitch-VOD ${n}`, channel: yt ? "Zwei Mikros" : "nightowl_tv", platform: yt ? "youtube" : "twitch", url });
  d.p.status = "ingesting";
  d.p.has_proxy = false;
  db.projects.set(d.p.id, d);
  runJob("ingest", d.p.id, d.p.id, [[0, "Metadaten werden geladen"], [0.15, "Beste SDR-Quelle wird gewählt (1080p60)"], [0.3, "Video wird geladen"], [0.75, "Vorschau-Proxy wird erstellt"], [0.9, "Wellenform wird berechnet"]], 5, () => {
    d.p.has_proxy = true;
    d.p.status = "ready";
    if (auto) setTimeout(() => analyzeProject(d), 300);
  });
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
        const vi = virality(0.35 + rnd() * 0.4);
        const clip: Clip = { id: id(), project_id: b, title: body.title, start: body.start, end: body.end, origin: "manual", score: 0.5, reasons: ["Manuell"], virality: vi.score, virality_info: vi, post: post(body.title, "Valorant"), settings: {} };
        d.clips.push(clip);
        return clip;
      }
      return [...d.clips].sort((x, y) => y.virality - x.virality);
    }
    if (c === "audio") return d.audio;
    if (c === "transcript") return { language: "de", model: "large-v3", segments: d.transcript };
    if (c === "analysis") return d.analysis;
    if (c === "analyze") return analyzeProject(d);
    if (c === "retry") return analyzeProject(d);
    if (c === "rescore") { d.clips.forEach((x) => { const vi = virality(x.virality / 100); x.virality = vi.score; x.virality_info = vi; }); return d.clips; }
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
    if (c === "export") {
      const ex = makeExport(clip, body);
      db.exports.set(ex.id, ex);
      clip.settings = body;
      const gpu = body.encoder_mode !== "cpu";
      const job = runJob("render", d.p.id, ex.id, [[0, "Quelle wird vorbereitet"], [0.1, body.captions !== "none" ? "Untertitel werden vorbereitet" : "Layout wird berechnet"], [0.22, "Lautheit wird gemessen (Pass 1)"], [0.32, gpu ? "Wird gerendert (NVENC p7, Zwei-Pass)" : "Wird gerendert (x264 slow)"], [0.92, "Vorschaubild"]], body.quality === "fast" ? 5 : 8, () => {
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

  if (a === "watches" && !b) {
    if (M === "POST") {
      const w: Watch = { id: id(), channel: String(body.channel).replace(/.*twitch\.tv\//, ""), enabled: true, auto_export: !!body.auto_export, top_n: body.top_n ?? 3,
        min_virality: body.min_virality ?? 55, export_settings: body.export_settings ?? {}, status: "idle", is_live: false, live_title: "", live_started_at: null,
        last_checked_at: now(), last_vod_id: "", last_project_id: "", error: "" };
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
