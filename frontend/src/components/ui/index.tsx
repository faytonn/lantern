// Lantern's small component library. Compact, neutral, keyboard-accessible.
import * as RadixDialog from "@radix-ui/react-dialog";
import * as RadixMenu from "@radix-ui/react-dropdown-menu";
import * as RadixTooltip from "@radix-ui/react-tooltip";
import clsx from "clsx";
import { AlertTriangle, Loader2, X } from "lucide-react";
import { forwardRef, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";

import type { Label } from "@/types/api";

export { clsx as cx };

// ------------------------------------------------------------------------------------------------ Button
type ButtonVariant = "primary" | "secondary" | "ghost" | "danger" | "ok" | "bad" | "unsure";
const variantClass: Record<ButtonVariant, string> = {
  primary: "bg-ink text-on-ink border-ink hover:bg-accent hover:border-accent",
  secondary: "bg-surface border-line-strong text-fg hover:bg-ink hover:text-on-ink",
  ghost: "border-transparent text-muted hover:text-fg hover:bg-surface-2",
  danger: "bg-surface border-bad text-bad hover:bg-bad hover:text-on-ink",
  ok: "border-ok bg-ok text-on-ink hover:brightness-110 border-2",
  bad: "border-bad bg-surface text-bad hover:bg-bad hover:text-on-ink border-2",
  unsure: "border-unsure bg-surface text-unsure hover:bg-unsure hover:text-on-ink border-2",
};

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: "xs" | "sm" | "md";
  loading?: boolean;
  icon?: ReactNode;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "secondary", size = "sm", loading, icon, className, children, disabled, ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      disabled={disabled || loading}
      className={clsx(
        "inline-flex items-center justify-center gap-1.5 border font-mono font-semibold uppercase tracking-[0.06em] whitespace-nowrap transition-colors select-none [&_svg]:shrink-0",
        "disabled:opacity-40 disabled:pointer-events-none",
        size === "xs" && "h-6 px-2 text-[10.5px]",
        size === "sm" && "h-7 px-2.5 text-[11px]",
        size === "md" && "h-11 px-3.5 text-[12px]",
        variantClass[variant],
        className,
      )}
      {...rest}
    >
      {loading ? <Loader2 className="size-3.5 animate-spin" /> : icon}
      {children}
    </button>
  );
});

export function IconButton({ label, className, ...rest }: ButtonProps & { label: string }) {
  return (
    <Tooltip content={label}>
      <Button variant="ghost" aria-label={label} className={clsx("w-7 px-0", className)} {...rest} />
    </Tooltip>
  );
}

// ------------------------------------------------------------------------------------------------ Inputs
const fieldClass =
  "w-full border border-line bg-surface px-2.5 text-[13px] text-fg placeholder:text-faint focus:border-ink focus:outline-none disabled:opacity-60";

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(function Input({ className, ...rest }, ref) {
  return <input ref={ref} className={clsx(fieldClass, "h-8", className)} {...rest} />;
});

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(function Textarea({ className, ...rest }, ref) {
  return <textarea ref={ref} className={clsx(fieldClass, "py-1.5 min-h-16", className)} {...rest} />;
});

export function Select({ className, children, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select className={clsx(fieldClass, "h-8 pr-7 appearance-none bg-[length:12px] bg-[right_8px_center] bg-no-repeat", className)} style={{ backgroundImage: CHEVRON }} {...rest}>
      {children}
    </select>
  );
}
const CHEVRON = `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12'%3E%3Cpath d='M2.5 4h7L6 8.5z' fill='%23707070'/%3E%3C/svg%3E")`;

export function Field({ label, hint, error, children, className }: { label: string; hint?: ReactNode; error?: string | null; children: ReactNode; className?: string }) {
  return (
    <label className={clsx("flex flex-col gap-1", className)}>
      <span className="label">{label}</span>
      {children}
      {error ? <span className="text-[12px] text-bad">{error}</span> : hint ? <span className="text-[11.5px] text-faint">{hint}</span> : null}
    </label>
  );
}

export function Checkbox({ checked, onChange, label, className }: { checked: boolean; onChange: (v: boolean) => void; label: ReactNode; className?: string }) {
  return (
    <label className={clsx("inline-flex items-center gap-2 cursor-pointer select-none text-[12.5px]", className)}>
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} className="size-3.5 accent-[var(--ink)]" />
      {label}
    </label>
  );
}

// ------------------------------------------------------------------------------------------- Indicators
export const LABEL_STYLE: Record<Label, { text: string; dot: string; chip: string; predicted: string; name: string }> = {
  OK: { text: "text-ok", dot: "bg-ok", chip: "bg-ok text-on-ink border-ok", predicted: "border-ok text-ok", name: "OK" },
  BAD: { text: "text-bad", dot: "bg-bad", chip: "bg-bad text-on-ink border-bad", predicted: "border-bad text-bad", name: "BAD" },
  UNSURE: { text: "text-unsure", dot: "bg-unsure", chip: "bg-unsure text-on-ink border-unsure", predicted: "border-unsure text-unsure", name: "UNSURE" },
};

export function LabelChip({ label, predicted, className }: { label: Label | null; predicted?: boolean; className?: string }) {
  if (!label) return <span className={clsx("inline-flex h-[18px] items-center border border-line px-1.5 font-mono text-[10.5px] text-faint", className)}>—</span>;
  const s = LABEL_STYLE[label];
  return (
    <span
      className={clsx("inline-flex h-[18px] items-center border px-1.5 font-mono text-[10.5px] font-bold tracking-[0.04em]", predicted ? clsx("border-dashed bg-transparent", s.predicted) : s.chip, className)}
      title={predicted ? "Machine prediction (not human-verified)" : "Human label"}
    >
      {s.name}
    </span>
  );
}

export function Badge({ children, tone = "neutral", className }: { children: ReactNode; tone?: "neutral" | "accent" | "ok" | "bad" | "unsure"; className?: string }) {
  const tones = {
    neutral: "text-muted border-line",
    accent: "text-accent border-accent",
    ok: "text-ok border-ok",
    bad: "text-bad border-bad",
    unsure: "text-unsure border-unsure",
  };
  return <span className={clsx("inline-flex h-[18px] items-center border px-1.5 font-mono text-[10.5px] font-medium tracking-[0.03em] whitespace-nowrap", tones[tone], className)}>{children}</span>;
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={clsx("size-4 animate-spin text-faint", className)} aria-label="Loading" />;
}

export function ProgressBar({ value, className, tone = "accent" }: { value: number; className?: string; tone?: "accent" | "ok" }) {
  return (
    <div className={clsx("h-1 w-full overflow-hidden bg-surface-3", className)} role="progressbar" aria-valuenow={Math.round(value * 100)} aria-valuemin={0} aria-valuemax={100}>
      <div className={clsx("h-full transition-[width] duration-300", tone === "ok" ? "bg-ok" : "bg-ink")} style={{ width: `${Math.max(0, Math.min(1, value)) * 100}%` }} />
    </div>
  );
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="inline-flex h-[18px] min-w-[18px] items-center justify-center bg-ink px-1 font-mono text-[10.5px] font-semibold text-on-ink">{children}</kbd>;
}

// ----------------------------------------------------------------------------------------------- States
export function EmptyState({ title, children, action, icon, className }: { title: string; children?: ReactNode; action?: ReactNode; icon?: ReactNode; className?: string }) {
  return (
    <div className={clsx("flex flex-col items-center justify-center gap-2 px-6 py-10 text-center", className)}>
      {icon && <div className="mb-1 text-faint">{icon}</div>}
      <div className="font-mono text-[12px] font-semibold tracking-[0.08em] uppercase">{title}</div>
      {children && <div className="max-w-md text-[12.5px] text-muted">{children}</div>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function ErrorState({ error, retry, className }: { error: unknown; retry?: () => void; className?: string }) {
  const message = error instanceof Error ? error.message : String(error ?? "Unknown error");
  return (
    <div className={clsx("flex flex-col items-center justify-center gap-2 px-6 py-8 text-center", className)} role="alert">
      <AlertTriangle className="size-5 text-bad" />
      <div className="font-mono text-[12px] font-semibold tracking-[0.08em] uppercase">Could not load this</div>
      <div className="max-w-md text-[12px] text-muted">{message}</div>
      {retry && (
        <Button size="xs" onClick={retry} className="mt-1">
          Try again
        </Button>
      )}
    </div>
  );
}

export function LoadingBlock({ label = "Loading", className }: { label?: string; className?: string }) {
  return (
    <div className={clsx("flex items-center justify-center gap-2 py-10 text-[12.5px] text-muted", className)}>
      <Spinner /> {label}
    </div>
  );
}

// ---------------------------------------------------------------------------------------------- Layout
export function Section({ title, actions, children, className, bodyClassName }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; bodyClassName?: string }) {
  return (
    <section className={clsx("border border-line border-t-2 border-t-ink bg-surface", className)}>
      {(title || actions) && (
        <header className="flex min-h-9 items-center justify-between gap-2 border-b border-line px-3 py-1.5">
          <h2 className="label !text-fg">{title}</h2>
          <div className="flex items-center gap-1.5">{actions}</div>
        </header>
      )}
      <div className={clsx("p-3", bodyClassName)}>{children}</div>
    </section>
  );
}

const TONE_TEXT = { ok: "text-ok", bad: "text-bad", unsure: "text-unsure", accent: "text-accent" } as const;

/** A number with what it is counted over. Every metric in Lantern states its denominator. */
export function Metric({ label, value, sub, hint, tone }: { label: string; value: ReactNode; sub?: ReactNode; hint?: string; tone?: "ok" | "bad" | "unsure" | "accent" }) {
  return (
    <div className="min-w-0" title={hint}>
      <div className={clsx("tabular font-mono text-[24px] leading-8 font-semibold", tone && TONE_TEXT[tone])}>{value}</div>
      <div className="label truncate">{label}</div>
      {sub && <div className="mt-0.5 truncate text-[11px] text-faint">{sub}</div>}
    </div>
  );
}

export function Tabs<T extends string>({ value, onChange, items, className }: { value: T; onChange: (v: T) => void; items: { value: T; label: ReactNode }[]; className?: string }) {
  return (
    <div role="tablist" className={clsx("inline-flex border border-ink", className)}>
      {items.map((item) => (
        <button
          key={item.value}
          role="tab"
          aria-selected={item.value === value}
          onClick={() => onChange(item.value)}
          className={clsx("h-7 border-l border-ink px-3 font-mono text-[11px] font-semibold tracking-[0.05em] uppercase transition-colors first:border-l-0", item.value === value ? "bg-ink text-on-ink" : "text-fg hover:bg-surface-2")}
        >
          {item.label}
        </button>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------------- Overlays (Radix)
export function Tooltip({ content, children, side = "bottom" }: { content: ReactNode; children: ReactNode; side?: "top" | "bottom" | "left" | "right" }) {
  return (
    <RadixTooltip.Root delayDuration={350}>
      <RadixTooltip.Trigger asChild>{children}</RadixTooltip.Trigger>
      <RadixTooltip.Portal>
        <RadixTooltip.Content side={side} sideOffset={5} className="z-50 max-w-xs bg-ink px-2 py-1 font-mono text-[11px] text-on-ink">
          {content}
        </RadixTooltip.Content>
      </RadixTooltip.Portal>
    </RadixTooltip.Root>
  );
}
export const TooltipProvider = RadixTooltip.Provider;

export function Dialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  footer,
  width = "max-w-lg",
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  width?: string;
}) {
  return (
    <RadixDialog.Root open={open} onOpenChange={onOpenChange}>
      <RadixDialog.Portal>
        <RadixDialog.Overlay className="fixed inset-0 z-40 bg-white/60 dark:bg-black/60" />
        <RadixDialog.Content className={clsx("hard-shadow fixed top-1/2 left-1/2 z-50 flex max-h-[88vh] w-[calc(100vw-2rem)] -translate-x-1/2 -translate-y-1/2 flex-col border-2 border-ink bg-surface", width)}>
          <div className="flex items-start justify-between gap-4 border-b border-line px-4 py-3">
            <div>
              <RadixDialog.Title className="text-[17px] font-bold tracking-[-0.01em]">{title}</RadixDialog.Title>
              {description && <RadixDialog.Description className="mt-0.5 text-[12px] text-muted">{description}</RadixDialog.Description>}
            </div>
            <RadixDialog.Close asChild>
              <Button variant="ghost" size="xs" className="w-6 px-0" aria-label="Close">
                <X className="size-3.5" />
              </Button>
            </RadixDialog.Close>
          </div>
          <div className="scroll-thin overflow-y-auto px-4 py-3">{children}</div>
          {footer && <div className="flex justify-end gap-2 border-t-2 border-ink px-4 py-2.5">{footer}</div>}
        </RadixDialog.Content>
      </RadixDialog.Portal>
    </RadixDialog.Root>
  );
}

export function Menu({ trigger, items, align = "end" }: { trigger: ReactNode; items: ({ label: ReactNode; onSelect: () => void; danger?: boolean; disabled?: boolean } | "separator")[]; align?: "start" | "end" }) {
  return (
    <RadixMenu.Root>
      <RadixMenu.Trigger asChild>{trigger}</RadixMenu.Trigger>
      <RadixMenu.Portal>
        <RadixMenu.Content align={align} sideOffset={4} className="hard-shadow z-50 min-w-44 border-2 border-ink bg-surface p-1">
          {items.map((item, i) =>
            item === "separator" ? (
              <RadixMenu.Separator key={i} className="my-1 h-px bg-line" />
            ) : (
              <RadixMenu.Item
                key={i}
                disabled={item.disabled}
                onSelect={item.onSelect}
                className={clsx("flex h-7 cursor-default items-center px-2 font-mono text-[11.5px] outline-none data-[disabled]:opacity-40 data-[highlighted]:bg-ink data-[highlighted]:text-on-ink", item.danger && "text-bad")}
              >
                {item.label}
              </RadixMenu.Item>
            ),
          )}
        </RadixMenu.Content>
      </RadixMenu.Portal>
    </RadixMenu.Root>
  );
}
