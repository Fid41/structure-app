import js from "@eslint/js";
import prettier from "eslint-config-prettier";
import reactHooks from "eslint-plugin-react-hooks";
import { defineConfig } from "eslint/config";
import globals from "globals";
import tseslint from "typescript-eslint";

export default defineConfig(
  {
    ignores: [
      "**/dist/**",
      "**/node_modules/**",
      "engine/**",
      "docs/**",
      "ui/src/api/generated/**",
    ],
  },
  js.configs.recommended,
  tseslint.configs.strict,
  {
    files: ["ui/**/*.{ts,tsx}"],
    extends: [reactHooks.configs.flat.recommended],
    languageOptions: { globals: globals.browser },
  },
  {
    files: ["app/**/*.ts", "scripts/**/*.mjs", "*.js"],
    languageOptions: { globals: globals.node },
  },
  prettier,
);
