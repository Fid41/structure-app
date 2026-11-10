// Exports the engine's OpenAPI schema and generates TypeScript types for the UI.
// Usage: npm run api:generate
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../", import.meta.url));
const outDir = fileURLToPath(new URL("../ui/src/api/generated/", import.meta.url));
const schemaJson = `${outDir}openapi.json`;
const schemaTs = `${outDir}schema.ts`;

function run(command, args) {
  const result = spawnSync(command, args, { cwd: root, stdio: "inherit", shell: false });
  if (result.status !== 0) process.exit(result.status ?? 1);
}

run(process.execPath, ["scripts/py.mjs", "-m", "engine.api.export_openapi", "--out", schemaJson]);
// openapi-typescript lives in the scripts/api-gen workspace (it needs TypeScript 5).
run(process.execPath, [
  fileURLToPath(new URL("./api-gen/node_modules/openapi-typescript/bin/cli.js", import.meta.url)),
  schemaJson,
  "--output",
  schemaTs,
]);
