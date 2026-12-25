import { demoMedia } from "../demo/urls";
import type { PhoneInfo, WaitingClip,
  CaptionCatalog,
  CaptionOpts,
  CaptionText,
  Analysis, ApiErrorBody, AudioData, Calibration, Clip, Export, ExportSettings, Job, LiveSession, PostText, Project,
  Rect, Settings, StorageUsage, CleanupResult, SystemReport, TikTokDraft, TikTokOverview, TikTokVideoDetail, Transcript, Watch,
} from "./types";

export class ApiError extends Error {
  code: string;
  hint: string;
  detail: string;
  status: number;
  constructor(body: ApiErrorBody, status: number) {
    super(body.message);
    this.code = body.code;
    this.hint = body.hint ?? "";
    this.detail = body.detail ?? "";
    this.status = status;
  }
}

async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      method,
      headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError({ code: "BACKEND_OFFLINE", message: "Backend nicht erreichbar.", hint: "Läuft ClipForge? Starte es mit start.ps1." }, 0);
  }
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = (data as { error?: ApiErrorBody }).error ?? { code: "HTTP_" + res.status, message: res.statusText };
    throw new ApiError(err, res.status);
  }
  return data as T;
}

const DEMO = import.meta.env.VITE_DEMO === "1";

export const api = {
  system: () => req<SystemReport>("GET", "/system"),
  settings: () => req<Settings>("GET", "/settings"),
  saveSettings: (s: Settings) => req<Settings>("PUT", "/settings", s),

  projects: () => req<Project[]>("GET", "/projects"),
  project: (id: string) => req<Project>("GET", `/projects/${id}`),
  createProject: (url: string, autoAnalyze: boolean, opts: Record<string, unknown> = {}) =>
    req<Project>("POST", "/projects", { url, auto_analyze: autoAnalyze, analyze_options: opts }),
  deleteProject: (id: string) => req<void>("DELETE", `/projects/${id}`),
  retryProject: (id: string) => req<Job>("POST", `/projects/${id}/retry`),
  restoreMedia: (id: string) => req<Job>("POST", `/projects/${id}/restore-media`),
  analyze: (id: string, opts: Record<string, unknown>) => req<Job>("POST", `/projects/${id}/analyze`, opts),
  audio: (id: string) => req<AudioData>("GET", `/projects/${id}/audio`),
  transcript: (id: string) => req<Transcript>("GET", `/projects/${id}/transcript`),
  captions: (cid: string) => req<CaptionText>("GET", `/clips/${cid}/captions`),
  prepareCaptions: (cid: string) => req<Job>("POST", `/clips/${cid}/captions/prepare`),
  saveCaptions: (cid: string, segments: NonNullable<CaptionText["segments"]>) => req<CaptionText>("PUT", `/clips/${cid}/captions`, { segments }),
  resetCaptions: (cid: string) => req<void>("DELETE", `/clips/${cid}/captions`),
  analysis: (id: string) => req<Analysis>("GET", `/projects/${id}/analysis`),
  detectFacecam: (id: string, start: number, end: number) =>
    req<{ facecam: Rect | null; coverage: number; detector: string }>("POST", `/projects/${id}/facecam`, { start, end }),
  mediaUrl: (id: string) => (DEMO ? demoMedia.media(id) : `/api/projects/${id}/media`),

  clips: (pid: string) => req<Clip[]>("GET", `/projects/${pid}/clips`),
  createClip: (pid: string, c: { title: string; start: number; end: number }) => req<Clip>("POST", `/projects/${pid}/clips`, c),
  updateClip: (id: string, c: Partial<Pick<Clip, "title" | "start" | "end" | "settings" | "waiting">> & { post?: PostText }) => req<Clip>("PATCH", `/clips/${id}`, c),
  generatePost: (id: string, ai = true) => req<Clip>("POST", `/clips/${id}/post?ai=${ai}`),
  rescore: (pid: string) => req<Clip[]>("POST", `/projects/${pid}/rescore`),
  deleteClip: (id: string) => req<void>("DELETE", `/clips/${id}`),
  waiting: () => req<WaitingClip[]>("GET", "/waiting"),
  removedWaiting: () => req<WaitingClip[]>("GET", "/waiting?removed=true"),
  applyWaiting: (settings: ExportSettings, future: boolean) => req<{ updated: number }>("PUT", "/waiting/settings", { settings, future }),
  exportWaiting: (clip_ids?: string[]) => req<Export[]>("POST", "/waiting/export", { clip_ids: clip_ids ?? null }),
  exportClip: (id: string, s: ExportSettings) => req<Export>("POST", `/clips/${id}/export`, s),

  exports: (projectId?: string) => req<Export[]>("GET", `/exports${projectId ? `?project_id=${projectId}` : ""}`),
  resumeExport: (id: string) => req<Job>("POST", `/exports/${id}/resume`),
  deleteExport: (id: string) => req<void>("DELETE", `/exports/${id}`),
  openFolder: (id: string) => req<{ folder: string }>("POST", `/exports/${id}/open-folder`),
  exportFile: (id: string, download = false) => (DEMO ? demoMedia.exportFile(id) : `/api/exports/${id}/file${download ? "?download=true" : ""}`),
  exportVolume: (id: string, volume: number) => req<Export>("PUT", `/exports/${id}/volume`, { volume }),
  exportThumb: (id: string) => (DEMO ? demoMedia.exportThumb(id) : `/api/exports/${id}/thumb`),
  captionStyles: () => req<CaptionCatalog>("GET", "/caption-styles"),
  captionPreview: (p: { style: string; opts?: CaptionOpts | null; anim?: string; glass?: string; aspect?: string; layout?: string; headline?: string; clip?: string | null; tile?: boolean }) => {
    if (DEMO) return demoMedia.captionPreview(p);
    const q = new URLSearchParams({ style: p.style, anim: p.anim ?? "auto", glass: p.glass ?? "dark", aspect: p.aspect ?? "9:16" });
    const opts = Object.fromEntries(Object.entries(p.opts ?? {}).filter(([, v]) => v !== undefined && v !== null));
    if (Object.keys(opts).length) q.set("opts", JSON.stringify(opts));
    if (p.layout) q.set("layout", p.layout);
    if (p.headline?.trim()) q.set("headline", p.headline);
    if (p.clip) q.set("clip", p.clip);
    if (p.tile) q.set("tile", "true");
    return `/api/caption-preview?${q}`;
  },
  exportSrt: (id: string) => (DEMO ? "#" : `/api/exports/${id}/srt`),
  addPublished: (id: string, url: string) => req<Export>("POST", `/exports/${id}/published`, { url }),
  removePublished: (id: string, url: string) => req<Export>("DELETE", `/exports/${id}/published?url=${encodeURIComponent(url)}`),
  refreshStats: (id: string) => req<Export>("POST", `/exports/${id}/stats`),
  feedback: () => req<Calibration>("GET", "/feedback"),
  calibrate: () => req<Calibration>("POST", "/feedback/calibrate"),
  refreshFeedback: () => req<Calibration & { refreshed: number }>("POST", "/feedback/refresh"),

  tiktokOverview: (account: string, days: number) => req<TikTokOverview>("GET", `/tiktok/overview?days=${days}${account ? `&account=${account}` : ""}`),
  tiktokVideo: (id: string) => req<TikTokVideoDetail>("GET", `/tiktok/videos/${id}`),
  tiktokSync: () => req<{ accounts: number; videos: number; failed: number }>("POST", "/tiktok/sync"),
  tiktokAdd: (username: string) => req<{ id: string }>("POST", "/tiktok/accounts", { username }),
  tiktokRemove: (id: string) => req<void>("DELETE", `/tiktok/accounts/${id}`),
  tiktokLoginInfo: () => req<{ redirect_uri: string; scopes: string[]; upload_scope: string; configured: boolean }>("GET", "/tiktok/login"),
  tiktokLogin: (upload: boolean, dashboard = false) => req<{ url: string }>("POST", "/tiktok/login", { upload, dashboard }),
  tiktokDrafts: () => req<TikTokDraft[]>("GET", "/tiktok/drafts"),
  tiktokDraftsAll: () => req<TikTokDraft[]>("GET", "/tiktok/drafts?limit=1000"),
  addDraft: (export_id: string, account_id: string) => req<void>("POST", "/tiktok/drafts", { export_id, account_id }),
  retryDraft: (id: string) => req<void>("POST", `/tiktok/drafts/${id}/retry`),
  draftToPhone: (id: string) => req<void>("POST", `/tiktok/drafts/${id}/phone`),
  phone: () => req<PhoneInfo>("GET", "/tiktok/phone"),
  setPhone: (enabled: boolean) => req<PhoneInfo>("PUT", "/tiktok/phone", { enabled }),
  testPhone: () => req<void>("POST", "/tiktok/phone/test"),
  discardDraft: (id: string) => req<void>("DELETE", `/tiktok/drafts/${id}`),

  watches: () => req<Watch[]>("GET", "/watches"),
  addWatch: (w: { channel: string; auto_export: boolean; top_n: number; min_virality: number; export_settings: Partial<ExportSettings>; mode: Watch["mode"]; clips_per_day: number; tiktok_account_id: string }) => req<Watch>("POST", "/watches", w),
  updateWatch: (id: string, w: Partial<Pick<Watch, "enabled" | "auto_export" | "top_n" | "min_virality" | "export_settings" | "mode" | "clips_per_day" | "review" | "tiktok_account_id" | "tiktok_handle">>) => req<Watch>("PATCH", `/watches/${id}`, w),
  deleteWatch: (id: string) => req<void>("DELETE", `/watches/${id}`),
  checkWatch: (id: string) => req<Watch>("POST", `/watches/${id}/check`),
  processLatest: (id: string) => req<{ project_id: string; vod: { id: string; title: string } }>("POST", `/watches/${id}/process-latest`),

  jobs: (active = false) => req<Job[]>("GET", `/jobs?active=${active}`),
  cancelJob: (id: string) => req<{ cancelled: boolean }>("POST", `/jobs/${id}/cancel`),
  resumeJob: (id: string) => req<Job>("POST", `/jobs/${id}/resume`),
  storage: () => req<StorageUsage>("GET", "/storage"),
  cleanup: (dryRun = false) => req<CleanupResult>("POST", `/storage/cleanup?dry_run=${dryRun}`),

  live: () => req<LiveSession[]>("GET", "/live"),
  liveStart: (url: string, buffer_minutes: number) => req<LiveSession>("POST", "/live", { url, buffer_minutes }),
  liveClip: (id: string, seconds: number) => req<Project>("POST", `/live/${id}/clip`, { seconds }),
  liveStop: (id: string) => req<void>("DELETE", `/live/${id}`),
};
