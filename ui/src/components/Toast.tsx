import { CircleAlert, Info, X, type LucideIcon } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { IconButton } from "./IconButton";
import { ToastContext, type ToastInput, type ToastTone } from "./toastContext";

/** Info toasts close themselves; error toasts stay until the user closes them. */
export const INFO_TOAST_DURATION_MS = 5000;

interface ToastItem extends ToastInput {
  id: number;
}

const TONES: Record<ToastTone, { icon: LucideIcon; label: string; className: string }> = {
  info: { icon: Info, label: "Info", className: "border-accent text-brand-text" },
  error: {
    icon: CircleAlert,
    label: "Error",
    className: "border-status-fail text-status-fail-text",
  },
};

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const nextId = useRef(1);
  const timers = useRef(new Map<number, ReturnType<typeof setTimeout>>());

  const dismiss = useCallback((id: number) => {
    clearTimeout(timers.current.get(id));
    timers.current.delete(id);
    setToasts((list) => list.filter((t) => t.id !== id));
  }, []);

  const show = useCallback(
    (toast: ToastInput) => {
      const id = nextId.current++;
      setToasts((list) => [...list, { ...toast, id }]);
      if (toast.tone === "info") {
        timers.current.set(
          id,
          setTimeout(() => dismiss(id), INFO_TOAST_DURATION_MS),
        );
      }
    },
    [dismiss],
  );

  useEffect(() => {
    const pending = timers.current;
    return () => pending.forEach((timer) => clearTimeout(timer));
  }, []);

  return (
    <ToastContext.Provider value={show}>
      {children}
      <div
        role="region"
        aria-label="Notifications"
        className="fixed right-4 bottom-12 z-50 flex w-80 flex-col gap-2"
      >
        {toasts.map((toast) => {
          const tone = TONES[toast.tone];
          const Icon = tone.icon;
          return (
            <div
              key={toast.id}
              role={toast.tone === "error" ? "alert" : "status"}
              className="flex items-start gap-2 rounded border border-border bg-surface p-2 font-sans text-sm text-text shadow"
            >
              <span
                className={`mt-0.5 inline-flex items-center gap-1 border-l-2 pl-1.5 text-xs font-semibold ${tone.className}`}
              >
                <Icon size={14} aria-hidden="true" />
                {tone.label}
              </span>
              <p className="flex-1">{toast.message}</p>
              <IconButton icon={X} label="Dismiss" onClick={() => dismiss(toast.id)} />
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}
