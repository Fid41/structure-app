// Helpers for running the engine sidecar. No Electron imports, so they can be unit tested.
import { randomBytes } from "node:crypto";
import { createServer } from "node:net";
import path from "node:path";

export const ENGINE_HOST = "127.0.0.1";
export const TOKEN_HEADER = "X-Engine-Token";
export const HEALTH_PATH = "/api/v1/health";
export const CLOSE_PROJECT_PATH = "/api/v1/project/close";
export const CLOSE_PROJECT_TIMEOUT_MS = 2_000;
export const HEALTH_TIMEOUT_MS = 15_000;
export const HEALTH_INTERVAL_MS = 250;
const HEALTH_REQUEST_TIMEOUT_MS = 1_000;
const TOKEN_BYTES = 32;

export interface EngineConnection {
  port: number;
  token: string;
}

export interface EngineCommand {
  command: string;
  args: string[];
  cwd: string;
}

/** Ask the OS for a free TCP port on 127.0.0.1. */
export function findFreePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const server = createServer();
    server.unref();
    server.on("error", reject);
    server.listen(0, ENGINE_HOST, () => {
      const address = server.address();
      if (address === null || typeof address === "string") {
        server.close();
        reject(new Error("Could not read the port the OS assigned"));
        return;
      }
      server.close(() => resolve(address.port));
    });
  });
}

/** A fresh random per-session token. */
export function createToken(): string {
  return randomBytes(TOKEN_BYTES).toString("hex");
}

/** How to start the engine in development: the repo's engine/.venv Python running `-m engine`. */
export function resolveEngineCommand(
  repoRoot: string,
  platform: NodeJS.Platform,
  connection: EngineConnection,
): EngineCommand {
  // TODO(spec 27): in a packaged build, run the bundled PyInstaller sidecar instead.
  const engineDir = path.join(repoRoot, "engine");
  const python =
    platform === "win32"
      ? path.join(engineDir, ".venv", "Scripts", "python.exe")
      : path.join(engineDir, ".venv", "bin", "python");
  return {
    command: python,
    args: [
      "-m",
      "engine",
      "--port",
      String(connection.port),
      "--token",
      connection.token,
      "--exit-on-stdin-close",
    ],
    cwd: engineDir,
  };
}

export function healthUrl(port: number): string {
  return `http://${ENGINE_HOST}:${port}${HEALTH_PATH}`;
}

export interface WaitForHealthOptions {
  timeoutMs?: number;
  intervalMs?: number;
  fetchFn?: typeof fetch;
  /** Stop waiting early, e.g. when the engine process has already exited. */
  signal?: AbortSignal;
}

export class EngineStartError extends Error {
  override name = "EngineStartError";
}

/** Poll /health until it answers 200 with the token, or fail after the timeout. */
export async function waitForHealth(
  connection: EngineConnection,
  options: WaitForHealthOptions = {},
): Promise<void> {
  const timeoutMs = options.timeoutMs ?? HEALTH_TIMEOUT_MS;
  const intervalMs = options.intervalMs ?? HEALTH_INTERVAL_MS;
  const fetchFn = options.fetchFn ?? fetch;
  const deadline = Date.now() + timeoutMs;
  const url = healthUrl(connection.port);

  while (Date.now() < deadline) {
    if (options.signal?.aborted) {
      throw new EngineStartError("Engine process exited before it was ready");
    }
    try {
      const response = await fetchFn(url, {
        headers: { [TOKEN_HEADER]: connection.token },
        signal: AbortSignal.timeout(HEALTH_REQUEST_TIMEOUT_MS),
      });
      if (response.ok) {
        return;
      }
    } catch {
      // Not listening yet; try again.
    }
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
  }
  throw new EngineStartError(`Engine did not respond within ${timeoutMs / 1000} s`);
}

/**
 * Ask the engine to close the open project before it is stopped: pending changes are
 * saved and the lock file removed, so the next start does not report a crash (spec 08
 * step 2). Never throws; resolves true when the engine confirmed.
 */
export async function closeProject(
  connection: EngineConnection,
  options: { timeoutMs?: number; fetchFn?: typeof fetch } = {},
): Promise<boolean> {
  const fetchFn = options.fetchFn ?? fetch;
  try {
    const response = await fetchFn(
      `http://${ENGINE_HOST}:${connection.port}${CLOSE_PROJECT_PATH}`,
      {
        method: "POST",
        headers: { [TOKEN_HEADER]: connection.token },
        signal: AbortSignal.timeout(options.timeoutMs ?? CLOSE_PROJECT_TIMEOUT_MS),
      },
    );
    return response.ok;
  } catch {
    return false;
  }
}

/**
 * Command that kills the engine and all its children. On Windows the venv python.exe is a
 * launcher that starts the real interpreter as a child, so the whole tree must go.
 */
export function killCommand(pid: number, platform: NodeJS.Platform): EngineCommand | null {
  if (platform === "win32") {
    return { command: "taskkill", args: ["/PID", String(pid), "/T", "/F"], cwd: "." };
  }
  return null;
}
