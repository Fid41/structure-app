// Starts the engine sidecar, waits until it is healthy, and stops it exactly once.
import { spawn, spawnSync, type ChildProcess } from "node:child_process";
import {
  createToken,
  EngineStartError,
  findFreePort,
  killCommand,
  resolveEngineCommand,
  waitForHealth,
  type EngineConnection,
} from "./process.js";

const OUTPUT_TAIL_CHARS = 4_000;

export interface RunningEngine {
  connection: EngineConnection;
  stop(): void;
}

function stopChild(child: ChildProcess): void {
  if (child.exitCode !== null || child.signalCode !== null || child.pid === undefined) {
    return;
  }
  const kill = killCommand(child.pid, process.platform);
  if (kill) {
    // Synchronous so it also works inside process.on("exit").
    spawnSync(kill.command, kill.args, { windowsHide: true, stdio: "ignore" });
  } else {
    child.kill();
  }
}

/** Spawn the engine and resolve once /health answers. Kills it again if start-up fails. */
export async function startEngine(repoRoot: string): Promise<RunningEngine> {
  const connection: EngineConnection = { port: await findFreePort(), token: createToken() };
  const { command, args, cwd } = resolveEngineCommand(repoRoot, process.platform, connection);

  // stdin stays open as a pipe: the engine exits when it closes (i.e. when this process dies).
  const child = spawn(command, args, { cwd, stdio: ["pipe", "pipe", "pipe"], windowsHide: true });

  let outputTail = "";
  const collect = (chunk: Buffer): void => {
    outputTail = (outputTail + chunk.toString()).slice(-OUTPUT_TAIL_CHARS);
  };
  child.stdout.on("data", collect);
  child.stderr.on("data", collect);

  const exited = new AbortController();
  let spawnError: Error | null = null;
  child.on("error", (error) => {
    spawnError = error;
    exited.abort();
  });
  child.on("exit", () => exited.abort());

  let stopped = false;
  const stop = (): void => {
    if (stopped) return;
    stopped = true;
    stopChild(child);
  };

  try {
    await waitForHealth(connection, { signal: exited.signal });
  } catch (error) {
    stop();
    const reason = spawnError ?? error;
    const message = reason instanceof Error ? reason.message : String(reason);
    const details = outputTail.trim() ? `\n\nEngine output:\n${outputTail.trim()}` : "";
    throw new EngineStartError(`${message}\n\nCommand: ${command} -m engine${details}`);
  }

  return { connection, stop };
}
