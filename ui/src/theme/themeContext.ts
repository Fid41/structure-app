import { createContext } from "react";
import type { ResolvedTheme, ThemeMode } from "./themeStorage";

export interface ThemeContextValue {
  /** What the user chose. */
  mode: ThemeMode;
  /** What is actually shown ("system" resolved via the OS setting). */
  resolved: ResolvedTheme;
  setMode: (mode: ThemeMode) => void;
}

export const ThemeContext = createContext<ThemeContextValue | null>(null);
