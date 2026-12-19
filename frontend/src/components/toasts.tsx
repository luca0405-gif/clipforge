import { AlertTriangle, CheckCircle2, Info } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { create } from "zustand";
import { useMotion } from "../design/motion";
import { ApiError } from "../lib/api";

type Toast = { id: number; kind: "info" | "success" | "error"; title: string; body?: string };
type Store = { toasts: Toast[]; push: (t: Omit<Toast, "id">) => void; dismiss: (id: number) => void };

let seq = 0;
export const useToasts = create<Store>((set, get) => ({
  toasts: [],
  push: (t) => {
    const id = ++seq;
    set({ toasts: [...get().toasts.slice(-3), { ...t, id }] });
    setTimeout(() => get().dismiss(id), t.kind === "error" ? 8000 : 4200);
  },
  dismiss: (id) => set({ toasts: get().toasts.filter((t) => t.id !== id) }),
}));

export const toast = {
  info: (title: string, body?: string) => useToasts.getState().push({ kind: "info", title, body }),
  success: (title: string, body?: string) => useToasts.getState().push({ kind: "success", title, body }),
  error: (e: unknown, title?: string) => {
    if (e instanceof ApiError) useToasts.getState().push({ kind: "error", title: title ?? e.message, body: title ? e.message : e.hint });
    else useToasts.getState().push({ kind: "error", title: title ?? "Fehler", body: e instanceof Error ? e.message : String(e) });
  },
};

const ICON = { info: Info, success: CheckCircle2, error: AlertTriangle };

/** Toasts im Stil einer Apple-Dynamic-Island/HyperOS-Benachrichtigung: von oben einfedern. */
export function Toasts() {
  const toasts = useToasts((s) => s.toasts);
  const dismiss = useToasts((s) => s.dismiss);
  const m = useMotion();
  return (
    <div className="toasts" aria-live="polite">
      <AnimatePresence initial={false}>
        {toasts.map((t) => {
          const Icon = ICON[t.kind];
          return (
            <motion.div key={t.id} layout className={`toast glass strong refract ${t.kind}`} onClick={() => dismiss(t.id)}
              initial={{ opacity: 0, y: -24, scale: 0.86, filter: "blur(8px)" }}
              animate={{ opacity: 1, y: 0, scale: 1, filter: "blur(0px)" }}
              exit={{ opacity: 0, y: -16, scale: 0.9, filter: "blur(6px)", transition: { duration: 0.18 } }}
              transition={m.transition}>
              <div className="t-icon"><Icon /></div>
              <div className="col grow" style={{ gap: 2 }}>
                <div className="t-title">{t.title}</div>
                {t.body && <div className="t-body">{t.body}</div>}
              </div>
            </motion.div>
          );
        })}
      </AnimatePresence>
    </div>
  );
}
