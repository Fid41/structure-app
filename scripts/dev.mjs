// Starts the full app for development: Vite dev server (ui) + Electron (app), which starts the engine.
// Clears ELECTRON_RUN_AS_NODE (set by the VS Code terminal) so Electron runs as an app, not plain Node.
// Usage: npm run dev
import { spawn, spawnSync } from "node:child_process";

const devServerUrl = "http://localhost:5173";
const readyTimeoutMs = 30_000;

const env = { ...process.env };
delete env["ELECTRON_RUN_AS_NODE"];

const children = [];

function run(command, extraEnv = {}) {
  const child = spawn(command, { stdio: "inherit", shell: true, env: { ...env, ...extraEnv } });
  children.push(child);
  return child;
}

function stopAll() {
  for (const child of children) {
    if (child.exitCode !== null || child.pid === undefined) continue;
    if (process.platform === "win32") {
      spawnSync("taskkill", ["/pid", String(child.pid), "/T", "/F"], { stdio: "ignore" });
    } else {
      child.kill("SIGTERM");
    }
  }
}

async function waitForDevServer() {
  const deadline = Date.now() + readyTimeoutMs;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(devServerUrl);
      if (response.ok) return;
    } catch {
      // not up yet
    }
    await new Promise((resolve) => setTimeout(resolve, 300));
  }
  throw new Error(`Vite dev server did not start at ${devServerUrl} within ${readyTimeoutMs} ms`);
}

process.on("SIGINT", () => {
  stopAll();
  process.exit(130);
});

const vite = run("npm run dev -w ui -- --strictPort");
vite.on("exit", (code) => {
  stopAll();
  process.exit(code ?? 1);
});

try {
  await waitForDevServer();
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  stopAll();
  process.exit(1);
}

const electron = run("npm run start -w app", { VITE_DEV_SERVER_URL: devServerUrl });
electron.on("exit", (code) => {
  stopAll();
  process.exit(code ?? 0);
});
