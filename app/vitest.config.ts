import { defineConfig } from "vitest/config";

// Only run the TypeScript sources; never the compiled copies in dist/.
export default defineConfig({
  test: {
    include: ["src/**/*.test.ts"],
  },
});
