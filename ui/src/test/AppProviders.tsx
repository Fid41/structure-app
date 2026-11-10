import type { ReactNode } from "react";
import { ToastProvider } from "../components/Toast";
import { TooltipProvider } from "../components/Tooltip";
import { ThemeProvider } from "../theme/ThemeProvider";

/** Same provider stack as main.tsx, for tests. */
export function AppProviders({ children }: { children: ReactNode }) {
  return (
    <ThemeProvider>
      <TooltipProvider>
        <ToastProvider>{children}</ToastProvider>
      </TooltipProvider>
    </ThemeProvider>
  );
}
