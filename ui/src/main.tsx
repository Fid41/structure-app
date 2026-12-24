import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/600.css";
import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
// Inter only for the drawing sheet, the engine's measuring font (spec 28).
import "@fontsource-variable/inter";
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
