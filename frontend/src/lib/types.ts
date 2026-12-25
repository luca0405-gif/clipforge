export type ApiErrorBody = { code: string; message: string; hint?: string; detail?: string };

export type Project = {
  id: string;
  url: string;
  platform: "youtube" | "twitch" | "local";
  kind: string;
  source_id: string;
  title: string;
  channel: string;
  duration: number;
  thumbnail: string;
  width: number;
  height: number;
  fps: number;
  status: "ingesting" | "ready" | "analyzing" | "analyzed" | "error";
  error: ApiErrorBody | null;
  meta: { chapters?: Chapter[]; heatmap?: unknown[]; start_hint?: number | null; max_height?: number; source_removed_at?: string };
  has_proxy: boolean;
  has_transcript: boolean;
  has_analysis: boolean;
  created_at: string;
  clip_count?: number;
  /** Clip eines aussortierten Projekts, sonst null */
  sorted_out_clip?: string | null;
};

export type Chapter = { start: number; end: number; title: string };

export type Rect = { x: number; y: number; w: number; h: number };

export type WordAnim = "auto" | "reveal" | "pop" | "bounce" | "highlight" | "fade" | "typewriter" | "slide" | "group";

export type CaptionOpts = {
  font?: string;
  color?: string;
  highlight?: string;
  outline_color?: string;
  box_color?: string;
  glow_color?: string;
  size?: number;
  outline?: number;
  position?: number;
  uppercase?: boolean;
  max_words?: number;
};

export type CaptionStyleInfo = {
  id: string;
  label: string;
  description: string;
  font: string;
  color: string;
  highlight: string;
  outline_color: string;
  box_color: string | null;
  glow_color: string | null;
  uppercase: boolean;
  max_words: number;
  position: number;
  animation: Exclude<WordAnim, "auto">;
  glass: boolean;
  outline: number;
  tilt: number;
};

export type CaptionCatalog = {
  styles: CaptionStyleInfo[];
  fonts: { id: string; label: string; family: string }[];
  animations: Exclude<WordAnim, "auto">[];
};

export type ExportSettings = {
  aspect: "9:16" | "1:1" | "16:9" | "4:5";
  layout: "crop" | "track" | "blur" | "fit" | "split";
  captions: string; // Preset-ID aus /caption-styles oder "none"
  caption_opts?: CaptionOpts | null;
  glass_mode: "dark" | "light";
  quality: "max" | "high" | "fast";
  normalize: boolean;
  volume: number;
  focus_x: number;
  focus_y: number;
  content?: Rect | null;
  facecam?: Rect | null;
  facecam_ratio: number;
  facecam_top: boolean;
  word_anim: WordAnim;
  resolution: "1080" | "2160";
  sharpen: boolean;
  encoder_mode: "auto" | "gpu" | "cpu";
  headline: string;
};

export type ViralityFactor = {
  key: string;
  label: string;
  /** Messwert 0..1, null = Signal fehlt */
  value: number | null;
  /** effektives Gewicht 0..1 (Summe = 1) */
  weight: number;
  /** Anteil am Score in Punkten (Summe = Score) */
  points: number;
  max_points: number;
  detail: string;
  effect: "pro" | "neutral" | "con" | "missing";
};

export type ViralityInfo = {
  score: number;
  parts: Partial<Record<"audience" | "hook" | "intensity" | "emotion" | "peak" | "payoff" | "length" | "speech", number>>;
  strengths: string[];
  weaknesses: string[];
  factors?: ViralityFactor[];
  summary?: string;
  details?: Record<string, string>;
};

export type StorageUsage = {
  sources: number; analysis: number; exports: number; cache: number; live: number; models: number; total: number;
  disk_free: number; disk_total: number; reclaimable: number; reclaimable_by_kind: Record<string, number>;
  rules: { cleanup_auto: boolean; keep_sources_days: number; temp_max_age_hours: number; storage_limit_gb: number };
  last_run: { at: string; freed_bytes: number; count: number } | null;
};

export type CleanupResult = {
  dry_run: boolean; freed_bytes: number; count: number; by_kind: Record<string, number>;
  items: { path: string; bytes: number; kind: string; reason: string }[];
};

export type PostText = { title: string; description: string; hashtags: string[]; source: string; note?: string };

export type Published = {
  platform: "youtube" | "tiktok" | "instagram";
  url: string;
  views: number | null;
  likes?: number | null;
  comments?: number | null;
  posted_at?: string | null;
  fetched_at?: string;
  error?: string;
};

export type Clip = {
  id: string;
  project_id: string;
  title: string;
  start: number;
  end: number;
  origin: "auto" | "manual";
  score: number;
  reasons: string[];
  virality: number;
  virality_info: ViralityInfo | Record<string, never>;
  post: PostText | Record<string, never>;
  settings: Partial<ExportSettings>;
  waiting: boolean;
};

/** Automatisch geholter Clip, der auf Freigabe zum Erstellen wartet. */
export type WaitingClip = {
  id: string; project_id: string; title: string; channel: string; duration: number; clip_created_at: string | null;
  settings: Partial<ExportSettings>; reasons: string[]; thumb_url: string; path: string;
};

export type Export = {
  id: string;
  clip_id: string;
  project_id: string;
  project_title?: string;
  job_id: string;
  title: string;
  status: "queued" | "running" | "done" | "error" | "cancelled";
  path: string;
  thumb_path: string;
  srt_path: string;
  aspect: string;
  virality: number;
  virality_info: ViralityInfo | Record<string, never>;
  published: Published[];
  width: number;
  height: number;
  duration: number;
  size_bytes: number;
  settings: Record<string, unknown>;
  error: ApiErrorBody | null;
  created_at: string;
};

export type Job = {
  id: string;
  kind: "ingest" | "analyze" | "render" | "captions";
  project_id: string;
  ref_id: string;
  status: "queued" | "running" | "done" | "error" | "cancelled";
  progress: number;
  stage: string;
  error: ApiErrorBody | null;
  result: Record<string, unknown>;
  created_at: string;
};

export type Segment = { start: number; end: number; text: string; words: { start: number; end: number; word: string }[] };
export type CaptionWord = { start: number; end: number; word: string; p?: number | null };
export type CaptionText = { start: number; end: number; edited: boolean; segments: { start: number; end: number; text: string; words: CaptionWord[] }[] | null };
export type Transcript = { language: string; model: string; segments: Segment[] };
export type AudioData = { peaks: number[]; peaks_per_sec: number; loudness: number[] };
export type Highlight = { start: number; end: number; peak: number; score: number; reasons: string[]; title: string };
export type Analysis = {
  score: number[];
  signals: Record<string, number[]>;
  scenes: number[];
  highlights: Highlight[];
  chapters: Chapter[];
  ai_note?: string;
};

export type BinaryStatus = { name: string; found: boolean; path: string; version: string; required: boolean; purpose: string; hint: string };
export type SystemReport = { platform: string; python: string; binaries: BinaryStatus[]; encoders: string[]; cuda: boolean };
export type Settings = Record<string, string | number | boolean>;
export type LiveSession = {
  id: string; url: string; platform: string; channel: string; buffer_minutes: number; running: boolean;
  error: string; buffered_seconds: number; started_at: number; clips: string[];
};

export type Watch = {
  id: string;
  channel: string;
  enabled: boolean;
  auto_export: boolean;
  top_n: number;
  min_virality: number;
  export_settings: Partial<ExportSettings>;
  mode: "vod" | "clips";
  clips_per_day: number;
  review: boolean;
  tiktok_account_id: string;
  tiktok_handle: string;
  seen_clips: { slug: string; created: string; picked_at: string; project_id: string; state?: string }[];
  status: "idle" | "live" | "waiting_vod" | "processing" | "error";
  is_live: boolean;
  live_title: string;
  live_started_at: string | null;
  last_checked_at: string | null;
  last_vod_id: string;
  last_project_id: string;
  error: string;
};

export type Calibration = {
  samples: number;
  samples_now?: number;
  min_samples: number;
  calibrated: boolean;
  weights: Record<string, number>;
  default_weights: Record<string, number>;
  correlation_before: number | null;
  correlation_after: number | null;
  updated_at: string | null;
};

type TikTokMetrics = { views: number | null; likes: number | null; comments: number | null; shares: number | null; saves: number | null };
export type TikTokAccount = {
  id: string; source: "public" | "api"; username: string; display_name: string; avatar_url: string; error: string; synced_at: string | null; can_upload: boolean;
};
export type TikTokDraft = {
  id: string; export_id: string; project_id: string; account_id: string; account: string; title: string; channel: string; text: string;
  status: "waiting" | "processing" | "inbox" | "posted" | "error" | "expired" | "discarded";
  clip_created_at: string; created_at: string; sent_at: string | null; attempts: number; error: string; has_file: boolean;
};
export type PhoneInfo = { enabled: boolean; topic: string; server: string; link: string; qr: string };
export type TikTokVideo = TikTokMetrics & {
  id: string; account_id: string; title: string; url: string; cover_url: string; duration: number;
  posted_at: string | null; updated_at: string; listed: boolean;
  views_24h: number | null; views_7d: number | null; engagement: number | null; vs_median: number | null;
  clip: { export_id: string; project_id: string; title: string; virality: number } | null;
};
export type TikTokVideoDetail = TikTokVideo & { history: (TikTokMetrics & { at: string })[] };
export type TikTokOverview = {
  accounts: TikTokAccount[];
  totals: TikTokMetrics & { views_24h: number | null; views_7d: number | null; videos: number; engagement: number | null };
  daily: { date: string; views: number; covers_days: number }[];
  videos: TikTokVideo[];
  tracking_since: string | null;
  synced_at: string | null;
};
