import * as RDialog from "@radix-ui/react-dialog";
import * as RPopover from "@radix-ui/react-popover";
import * as RSlider from "@radix-ui/react-slider";
import * as RSwitch from "@radix-ui/react-switch";
import * as RTooltip from "@radix-ui/react-tooltip";
import { AlertTriangle, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { forwardRef, useId, type ButtonHTMLAttributes, type ReactNode } from "react";
import { useMotion } from "../design/motion";
import type { ApiErrorBody } from "../lib/types";

type BtnProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "default" | "primary" | "ghost" | "danger";
  size?: "sm" | "md" | "lg";
  icon?: boolean;
};

export const Button = forwardRef<HTMLButtonElement, BtnProps>(function Button(
  { variant = "default", size = "md", icon, className = "", children, ...rest }, ref,
) {
  const cls = ["btn", variant !== "default" && variant, size !== "md" && size, icon && "icon", className].filter(Boolean).join(" ");
  return (
    <motion.button ref={ref} className={cls} whileTap={{ scale: 0.96 }} transition={{ type: "spring", stiffness: 600, damping: 30 }}
      {...(rest as object)}>
      {children}
    </motion.button>
  );
});

export function Segmented<T extends string>({ value, onChange, options, block, label }: {
  value: T; onChange: (v: T) => void; options: { value: T; label: ReactNode; title?: string }[]; block?: boolean; label?: string;
}) {
  const id = useId();
  const m = useMotion();
  return (
    <div className={`segmented${block ? " block" : ""}`} role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} type="button" aria-pressed={value === o.value} title={o.title} onClick={() => onChange(o.value)}>
          {value === o.value && <motion.span layoutId={`seg-${id}`} className="seg-thumb" transition={m.quick} />}
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Slider({ value, onChange, onCommit, min = 0, max = 1, step = 0.01, label }: {
  value: number; onChange: (v: number) => void; /** nach dem Loslassen */ onCommit?: (v: number) => void; min?: number; max?: number; step?: number; label?: string;
}) {
  return (
    <RSlider.Root className="slider" value={[value]} min={min} max={max} step={step} onValueChange={(v) => onChange(v[0])} onValueCommit={(v) => onCommit?.(v[0])}>
      <RSlider.Track className="slider-track"><RSlider.Range className="slider-range" /></RSlider.Track>
      <RSlider.Thumb className="slider-thumb" aria-label={label} />
    </RSlider.Root>
  );
}

export function Switch({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label?: string }) {
  return (
    <RSwitch.Root className="switch" checked={checked} onCheckedChange={onChange} aria-label={label}>
      <RSwitch.Thumb className="switch-thumb" />
    </RSwitch.Root>
  );
}

/** Glas-Dialog mit theme-abhängiger Spring-/Kurvenanimation. */
export function Dialog({ open, onOpenChange, title, children, wide, actions }: {
  open: boolean; onOpenChange: (o: boolean) => void; title: ReactNode; children: ReactNode; wide?: boolean; actions?: ReactNode;
}) {
  const m = useMotion();
  return (
    <RDialog.Root open={open} onOpenChange={onOpenChange}>
      <AnimatePresence>
        {open && (
          <RDialog.Portal forceMount>
            <RDialog.Overlay asChild forceMount>
              <motion.div className="overlay-scrim" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.2 }} />
            </RDialog.Overlay>
            <RDialog.Content asChild forceMount aria-describedby={undefined}>
              <motion.div className={`dialog glass strong refract${wide ? " wide" : ""}`} {...m.overlay}>
                <div className="dialog-head">
                  <RDialog.Title asChild><h2 className="grow">{title}</h2></RDialog.Title>
                  {actions}
                  <RDialog.Close asChild><Button icon variant="ghost" aria-label="Schließen"><X /></Button></RDialog.Close>
                </div>
                {children}
              </motion.div>
            </RDialog.Content>
          </RDialog.Portal>
        )}
      </AnimatePresence>
    </RDialog.Root>
  );
}

export function Popover({ trigger, children, open, onOpenChange, align = "end" }: {
  trigger: ReactNode; children: ReactNode; open: boolean; onOpenChange: (o: boolean) => void; align?: "start" | "center" | "end";
}) {
  const m = useMotion();
  return (
    <RPopover.Root open={open} onOpenChange={onOpenChange}>
      <RPopover.Trigger asChild>{trigger}</RPopover.Trigger>
      <AnimatePresence>
        {open && (
          <RPopover.Portal forceMount>
            <RPopover.Content asChild forceMount align={align} sideOffset={10}>
              <motion.div className="popover glass strong refract" {...m.overlay}>{children}</motion.div>
            </RPopover.Content>
          </RPopover.Portal>
        )}
      </AnimatePresence>
    </RPopover.Root>
  );
}

export function Tip({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <RTooltip.Root delayDuration={350}>
      <RTooltip.Trigger asChild>{children}</RTooltip.Trigger>
      <RTooltip.Portal>
        <RTooltip.Content className="tooltip glass strong" sideOffset={8}>{label}</RTooltip.Content>
      </RTooltip.Portal>
    </RTooltip.Root>
  );
}

export function Progress({ value, indeterminate }: { value: number; indeterminate?: boolean }) {
  return (
    <div className={`progress${indeterminate ? " indeterminate" : ""}`} role="progressbar" aria-valuenow={Math.round(value * 100)} aria-valuemin={0} aria-valuemax={100}>
      <i style={{ width: `${Math.max(2, value * 100)}%` }} />
    </div>
  );
}

export function ErrorBox({ error, action }: { error: ApiErrorBody | { message: string; hint?: string; code?: string }; action?: ReactNode }) {
  return (
    <div className="error-box" role="alert">
      <AlertTriangle />
      <div className="col grow" style={{ gap: 4 }}>
        <strong style={{ fontSize: "var(--text-sm)" }}>{error.message}</strong>
        {error.hint && <span className="muted" style={{ fontSize: "var(--text-xs)" }}>{error.hint}</span>}
        {error.code && <code className="subtle mono">{error.code}</code>}
      </div>
      {action}
    </div>
  );
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="form-row">
      <span className="label">{label}</span>
      {children}
    </label>
  );
}
