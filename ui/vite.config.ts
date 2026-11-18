import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vitest/config";
import { devCspPlugin } from "./devCsp.ts";

export default defineConfig({
  // Relative asset paths so the built UI loads from file:// inside Electron.
  base: "./",
  plugins: [react(), tailwindcss(), devCspPlugin()],
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
  },
});
