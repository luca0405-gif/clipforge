import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { create } from "zustand";
import { toast, useToasts } from "../components/toasts";
import type { Job } from "./types";

type JobsState = { jobs: Record<string, Job>; connected: boolean; upsert: (j: Partial<Job> & { id: string }) => void; set: (jobs: Job[]) => void };

export const useJobs = create<JobsState>((set, get) => ({
  jobs: {},
  connected: false,
  upsert: (j) => set({ jobs: { ...get().jobs, [j.id]: { ...(get().jobs[j.id] ?? ({} as Job)), ...j } } }),
  set: (jobs) => set({ jobs: Object.fromEntries(jobs.map((j) => [j.id, j])) }),
}));

const KIND_LABEL: Record<string, string> = { ingest: "Import", analyze: "Analyse", render: "Export", captions: "Untertitel-Text" };

/** Verbindet den WebSocket, hält Job-Fortschritt aktuell und invalidiert betroffene Abfragen. */
export function useLiveUpdates() {
  const qc = useQueryClient();
  useEffect(() => {
    let ws: WebSocket | null = null;
    let retry = 0;
    let closed = false;
    let timer: number | undefined;

    const load = () => fetch("/api/jobs?limit=30").then((r) => r.json()).then((jobs: Job[]) => useJobs.getState().set(jobs)).catch(() => {});

    const connect = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}/api/ws`);
      ws.onopen = () => {
        retry = 0;
        useJobs.setState({ connected: true });
        load();
      };
      ws.onmessage = (ev) => {
        const e = JSON.parse(ev.data);
        if (e.type === "job.progress") {
          useJobs.getState().upsert({ id: e.id, kind: e.kind, project_id: e.project_id, ref_id: e.ref_id, progress: e.progress, stage: e.stage, status: "running" });
          return;
        }
        const job: Job = e.job;
        useJobs.getState().upsert(job);
        if (e.type === "job.created" || e.type === "job.started") {
          qc.invalidateQueries({ queryKey: ["projects"] });
          if (job.kind === "render") qc.invalidateQueries({ queryKey: ["exports"] });
        }
        if (e.type === "job.finished") {
          qc.invalidateQueries({ queryKey: ["projects"] });
          qc.invalidateQueries({ queryKey: ["project", job.project_id] });
          if (job.kind === "analyze") {
            qc.invalidateQueries({ queryKey: ["waiting"] });
            qc.invalidateQueries({ queryKey: ["clips", job.project_id] });
            qc.invalidateQueries({ queryKey: ["analysis", job.project_id] });
            qc.invalidateQueries({ queryKey: ["transcript", job.project_id] });
          }
          if (job.kind === "ingest") qc.invalidateQueries({ queryKey: ["audio", job.project_id] });
          if (job.kind === "render") qc.invalidateQueries({ queryKey: ["exports"] });
          if (job.kind === "captions") qc.invalidateQueries({ queryKey: ["captions", job.ref_id] });
          const label = KIND_LABEL[job.kind] ?? job.kind;
          if (job.status === "done") {
            if (job.kind === "render") toast.success("Export fertig", "Der Clip liegt in der Bibliothek.");
            if (job.kind === "analyze") toast.success("Analyse fertig", `${(job.result?.highlights as number) ?? 0} Highlights gefunden.`);
          } else if (job.status === "error" && job.error) {
            useToasts.getState().push({ kind: "error", title: `${label} fehlgeschlagen`, body: job.error.message + (job.error.hint ? ` – ${job.error.hint}` : "") });
          }
        }
      };
      ws.onclose = () => {
        useJobs.setState({ connected: false });
        if (!closed) timer = window.setTimeout(connect, Math.min(8000, 500 * 2 ** retry++));
      };
    };
    connect();
    return () => {
      closed = true;
      window.clearTimeout(timer);
      ws?.close();
    };
  }, [qc]);
}

