// Runs the engine's virtualenv Python with cwd = /engine, so ruff/mypy/pytest pick up pyproject.toml.
// Usage: node scripts/py.mjs -m pytest
import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const engineDir = fileURLToPath(new URL("../engine/", import.meta.url));
const python =
  process.platform === "win32"
    ? join(engineDir, ".venv", "Scripts", "python.exe")
    : join(engineDir, ".venv", "bin", "python");

if (!existsSync(python)) {
  console.error(`Engine virtualenv not found at ${python}. See README "Setup".`);
  process.exit(1);
}

const result = spawnSync(python, process.argv.slice(2), { cwd: engineDir, stdio: "inherit" });
process.exit(result.status ?? 1);
