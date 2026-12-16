import type {
  Analysis, ApiErrorBody, AudioData, Clip, Export, ExportSettings, Job, LiveSession, Project, Rect, Settings,
  SystemReport, Transcript,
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
  analyze: (id: string, opts: Record<string, unknown>) => req<Job>("POST", `/projects/${id}/analyze`, opts),
  audio: (id: string) => req<AudioData>("GET", `/projects/${id}/audio`),
  transcript: (id: string) => req<Transcript>("GET", `/projects/${id}/transcript`),
  analysis: (id: string) => req<Analysis>("GET", `/projects/${id}/analysis`),
  detectFacecam: (id: string, start: number, end: number) =>
    req<{ facecam: Rect | null; coverage: number; detector: string }>("POST", `/projects/${id}/facecam`, { start, end }),
  mediaUrl: (id: string) => `/api/projects/${id}/media`,

  clips: (pid: string) => req<Clip[]>("GET", `/projects/${pid}/clips`),
  createClip: (pid: string, c: { title: string; start: number; end: number }) => req<Clip>("POST", `/projects/${pid}/clips`, c),
  updateClip: (id: string, c: Partial<Pick<Clip, "title" | "start" | "end" | "settings">>) => req<Clip>("PATCH", `/clips/${id}`, c),
  deleteClip: (id: string) => req<void>("DELETE", `/clips/${id}`),
  exportClip: (id: string, s: ExportSettings) => req<Export>("POST", `/clips/${id}/export`, s),

  exports: (projectId?: string) => req<Export[]>("GET", `/exports${projectId ? `?project_id=${projectId}` : ""}`),
  deleteExport: (id: string) => req<void>("DELETE", `/exports/${id}`),
  openFolder: (id: string) => req<{ folder: string }>("POST", `/exports/${id}/open-folder`),
  exportFile: (id: string, download = false) => `/api/exports/${id}/file${download ? "?download=true" : ""}`,
  exportThumb: (id: string) => `/api/exports/${id}/thumb`,
  exportSrt: (id: string) => `/api/exports/${id}/srt`,

  jobs: (active = false) => req<Job[]>("GET", `/jobs?active=${active}`),
  cancelJob: (id: string) => req<{ cancelled: boolean }>("POST", `/jobs/${id}/cancel`),

  live: () => req<LiveSession[]>("GET", "/live"),
  liveStart: (url: string, buffer_minutes: number) => req<LiveSession>("POST", "/live", { url, buffer_minutes }),
  liveClip: (id: string, seconds: number) => req<Project>("POST", `/live/${id}/clip`, { seconds }),
  liveStop: (id: string) => req<void>("DELETE", `/live/${id}`),
};
