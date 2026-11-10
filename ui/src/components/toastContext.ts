import { createContext, useContext } from "react";

export type ToastTone = "info" | "error";

export interface ToastInput {
  tone: ToastTone;
  message: string;
}

export const ToastContext = createContext<((toast: ToastInput) => void) | null>(null);

/** Returns `toast({ tone, message })`. Must be used inside <ToastProvider>. */
export function useToast(): (toast: ToastInput) => void {
  const show = useContext(ToastContext);
  if (!show) {
    throw new Error("useToast must be used inside <ToastProvider>");
  }
  return show;
}
