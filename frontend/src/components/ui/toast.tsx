import clsx from "clsx";
import { createContext, useCallback, useContext, useState, type ReactNode } from "react";

type Toast = { id: number; message: ReactNode; tone: "info" | "error" | "ok"; action?: { label: string; run: () => void } };
const ToastContext = createContext<(t: Omit<Toast, "id">) => void>(() => {});

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const push = useCallback((t: Omit<Toast, "id">) => {
    const id = Date.now() + Math.random();
    setToasts((all) => [...all.slice(-3), { ...t, id }]);
    setTimeout(() => setToasts((all) => all.filter((x) => x.id !== id)), t.tone === "error" ? 7000 : 4500);
  }, []);
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div className="pointer-events-none fixed right-4 bottom-10 z-[60] flex flex-col gap-2" aria-live="polite">
        {toasts.map((t) => (
          <div
            key={t.id}
            className={clsx(
              "hard-shadow pointer-events-auto flex items-center gap-3 border-2 bg-surface px-3 py-2 text-[12.5px]",
              t.tone === "error" ? "border-bad" : "border-ink",
            )}
          >
            <span className={clsx("size-1.5 shrink-0", t.tone === "error" ? "bg-bad" : t.tone === "ok" ? "bg-ok" : "bg-accent")} />
            <span>{t.message}</span>
            {t.action && (
              <button className="font-mono text-[11px] font-bold tracking-[0.06em] uppercase text-accent hover:underline" onClick={t.action.run}>
                {t.action.label}
              </button>
            )}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export const useToast = () => useContext(ToastContext);
