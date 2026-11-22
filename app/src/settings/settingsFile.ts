// Reading `app-settings.json` safely (shared by the recent list and the app settings). A
// write always merges into what was just read, so a read that fails must never look like an
// empty file: that dropped the recent list once (founder, 2026-11-21: a second app instance
// and an in-place copy were writing while it was read). Missing → a new file; busy or
// half-written → read again; still unreadable → an error (nothing is written); corrupt after
// the retries → the file is kept aside as `…corrupt-<time>` and a new one started.

export const READ_ATTEMPTS = 5;
export const READ_RETRY_MS = 50;

export interface SettingsFileReadDeps {
  readFile(filePath: string): Promise<string>;
  rename(from: string, to: string): Promise<void>;
  settingsPath: string;
  sleep?: (ms: number) => Promise<void>;
  now?: () => Date;
}

const wait = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

function isMissing(error: unknown): boolean {
  return (error as { code?: unknown } | null)?.code === "ENOENT";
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
