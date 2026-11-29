import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { configDefaults, defineConfig } from "vitest/config";
import { devCspPlugin } from "./devCsp.ts";

export default defineConfig({
  // Relative asset paths so the built UI loads from file:// inside Electron.
  base: "./",
  plugins: [react(), tailwindcss(), devCspPlugin()],
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    // timing tests run in their own sequential pass (vitest.perf.config.ts)
    exclude: [...configDefaults.exclude, "src/**/*.perf.test.ts"],
  },
});
