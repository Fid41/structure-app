// Timing tests (`*.perf.test.ts`) in their own pass, one file at a time, after the main run:
// parallel test files compete for the CPU and made timing bounds flaky (founder: move the
// timing tests, never loosen the bounds).
import { configDefaults, defineConfig } from "vitest/config";
import base from "./vite.config.ts";

export default defineConfig({
  ...base,
  test: {
    ...base.test,
    include: ["src/**/*.perf.test.ts"],
    exclude: [...configDefaults.exclude],
    fileParallelism: false,
  },
});
