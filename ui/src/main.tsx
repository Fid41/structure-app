import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import { App } from "./App";
import { ToastProvider } from "./components/Toast";
import { TooltipProvider } from "./components/Tooltip";
import "./index.css";
import { applySavedTheme, ThemeProvider } from "./theme/ThemeProvider";

applySavedTheme(); // the first paint is in the saved theme
if (import.meta.env.DEV) void import("./features/dev/selectionTrace");

const rootElement = document.getElementById("root");
if (!rootElement) {
  throw new Error("Root element #root not found");
}

createRoot(rootElement).render(
  <StrictMode>
    <ThemeProvider>
      <TooltipProvider>
        <ToastProvider>
          <App />
        </ToastProvider>
      </TooltipProvider>
    </ThemeProvider>
  </StrictMode>,
);
