// Test-only child process (settingsProcesses.test.ts): writes the real settings file through
// the app's own stores and file system, as a second app instance would.
//   node settingsWriter.mjs <settingsPath> recent <count>   adds <count> recent projects
//   node settingsWriter.mjs <settingsPath> theme <count>    changes the theme <count> times
// The TypeScript sources import "./x.js"; this maps them to "./x.ts" (Node strips the types).
import { registerHooks } from "node:module";
import process from "node:process";

registerHooks({
  resolve(specifier, context, nextResolve) {
    if (
      specifier.startsWith(".") &&
      specifier.endsWith(".js") &&
      context.parentURL?.endsWith(".ts")
    )
      return nextResolve(specifier.replace(/\.js$/, ".ts"), context);
    return nextResolve(specifier, context);
  },
});

const [settingsPath, role, countText] = process.argv.slice(2);
const count = Number(countText);
const { nodeSettingsFs } = await import("../nodeSettingsFs.ts");
const { createRecentStore } = await import("../recent.ts");
const { APP_DEFAULTS, createAppSettingsStore, createSerial } = await import("../appSettings.ts");

const fs = { ...nodeSettingsFs(settingsPath), serial: createSerial() };
if (role === "recent") {
  const recent = createRecentStore({
    ...fs,
    exists: () => Promise.resolve(true),
    now: () => new Date(),
    caseInsensitive: true,
  });
  for (let i = 0; i < count; i++)
    await recent.add(`C:/jobs/job${String(i)}.mtsd`, `job${String(i)}`);
} else {
  const store = createAppSettingsStore(fs, APP_DEFAULTS);
  for (let i = 0; i < count; i++)
    await store.update({ theme: i === count - 1 ? "dark" : i % 2 ? "light" : "system" });
}
