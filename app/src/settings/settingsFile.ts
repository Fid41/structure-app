// Reading `app-settings.json` safely (shared by the recent list and the app settings). A
// write always merges into what was just read, so a read that fails must never look like an
// empty file: that dropped the recent list once (founder, 2026-11-21: a second app instance
// and an in-place copy were writing while it was read). Missing → a new file; busy or
// half-written → read again; still unreadable → an error (nothing is written); corrupt after
// the retries → the file is kept aside as `…corrupt-<time>` and a new one started.
//
// Writes (`updateSettingsFile`) are safe across processes (founder, 2026-11-29): each one
// holds a lock file (`app-settings.json.lock`, created exclusively) while it re-reads the
// file, changes only its own key and writes it back atomically (a temp file of its own, then
// a rename), so a change another app instance makes at the same moment is never lost. A lock
// left by a crashed instance is cleared once it is older than `LOCK_STALE_MS`.
import { randomUUID } from "node:crypto";
import { open, stat, unlink } from "node:fs/promises";

export const READ_ATTEMPTS = 5;
export const READ_RETRY_MS = 50;
export const LOCK_RETRY_MS = 20;
export const LOCK_WAIT_MS = 5000;
export const LOCK_STALE_MS = 10000;
export const RENAME_ATTEMPTS = 5;

export interface SettingsFileReadDeps {
  readFile(filePath: string): Promise<string>;
  rename(from: string, to: string): Promise<void>;
  settingsPath: string;
  sleep?: (ms: number) => Promise<void>;
  now?: () => Date;
}

const wait = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

const codeOf = (error: unknown) => (error as { code?: unknown } | null)?.code;

function isMissing(error: unknown): boolean {
  return codeOf(error) === "ENOENT";
}

/** The file's object; `{}` only when there is no file (or a corrupt one was kept aside). */
export async function readSettingsFile(
  deps: SettingsFileReadDeps,
): Promise<Record<string, unknown>> {
  const sleep = deps.sleep ?? wait;
  let lastError: unknown = null;
  let corrupt = false;
  for (let attempt = 0; attempt < READ_ATTEMPTS; attempt++) {
    if (attempt > 0) await sleep(READ_RETRY_MS);
    let text: string;
    try {
      text = await deps.readFile(deps.settingsPath);
    } catch (error) {
      if (isMissing(error)) return {};
      lastError = error; // busy (another process writing): try again
      corrupt = false;
      continue;
    }
    try {
      const parsed: unknown = JSON.parse(text);
      if (typeof parsed === "object" && parsed !== null && !Array.isArray(parsed))
        return parsed as Record<string, unknown>;
    } catch {
      // half-written or corrupt: try again
    }
    corrupt = true;
  }
  if (corrupt) {
    const stamp = (deps.now?.() ?? new Date()).toISOString().replace(/[:.]/g, "-");
    await deps.rename(deps.settingsPath, `${deps.settingsPath}.corrupt-${stamp}`);
    return {};
  }
  throw new Error(
    `The app settings file could not be read (${
      lastError instanceof Error ? lastError.message : String(lastError)
    }); nothing was changed`,
  );
}

/** Releases a held lock. */
export type Release = () => Promise<void>;

export interface SettingsFileWriteDeps extends SettingsFileReadDeps {
  writeFile(filePath: string, data: string): Promise<void>;
  /** Cross-process lock on the settings file; none in tests that use an in-memory file. */
  lock?: (settingsPath: string) => Promise<Release>;
}

const noLock = (): Promise<Release> => Promise.resolve(() => Promise.resolve());

/** Re-read the file, apply `change` (which returns the whole new file and a result) and write
 * it back, under the cross-process lock. Unreadable -> an error and nothing written. */
export async function updateSettingsFile<T>(
  deps: SettingsFileWriteDeps,
  change: (file: Record<string, unknown>) => { file: Record<string, unknown>; result: T },
): Promise<T> {
  const release = await (deps.lock ?? noLock)(deps.settingsPath);
  try {
    const { file, result } = change(await readSettingsFile(deps));
    const temp = `${deps.settingsPath}.${randomUUID()}.tmp`;
    await deps.writeFile(temp, JSON.stringify(file, null, 2));
    await renameRetrying(deps, temp);
    return result;
  } finally {
    await release();
  }
}

/** On Windows a rename over a file another process is reading fails for a moment. */
async function renameRetrying(deps: SettingsFileWriteDeps, temp: string): Promise<void> {
  const sleep = deps.sleep ?? wait;
  for (let attempt = 1; ; attempt++) {
    try {
      await deps.rename(temp, deps.settingsPath);
      return;
    } catch (error) {
      const busy = ["EPERM", "EBUSY", "EACCES"].includes(String(codeOf(error)));
      if (!busy || attempt >= RENAME_ATTEMPTS) throw error;
      await sleep(READ_RETRY_MS);
    }
  }
}

/** The lock file beside the settings file, held by one process at a time. */
export async function fileLock(settingsPath: string): Promise<Release> {
  const lockPath = `${settingsPath}.lock`;
  const deadline = Date.now() + LOCK_WAIT_MS;
  for (;;) {
    try {
      const handle = await open(lockPath, "wx");
      await handle.writeFile(String(process.pid));
      await handle.close();
      return () => unlink(lockPath).catch(() => undefined);
    } catch (error) {
      // EPERM: on Windows a lock being deleted cannot be created again for a moment
      if (codeOf(error) !== "EEXIST" && codeOf(error) !== "EPERM") throw error;
      const age_ms = await stat(lockPath).then(
        (s) => Date.now() - s.mtimeMs,
        () => 0,
      );
      if (age_ms > LOCK_STALE_MS) {
        await unlink(lockPath).catch(() => undefined); // left by a crashed instance
        continue;
      }
      if (Date.now() > deadline)
        throw new Error(
          "The app settings file is in use by another app window; nothing was changed",
          { cause: error },
        );
      await wait(LOCK_RETRY_MS);
    }
  }
}
