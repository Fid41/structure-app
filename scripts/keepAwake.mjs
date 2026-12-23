// Keeps the PC from sleeping while the full check runs (founder, 2026-12-23: a sleep cut a run
// short). On Windows a PowerShell child holds SetThreadExecutionState(ES_CONTINUOUS |
// ES_SYSTEM_REQUIRED) on its own thread and waits on its stdin: closing the pipe (release, or
// the wrapper ending in any way, Ctrl+C or a crash included) ends it, and the flag goes with
// its thread. Elsewhere it does nothing.
import { spawn } from "node:child_process";

export const ES_CONTINUOUS = 0x80000000;
export const ES_SYSTEM_REQUIRED = 0x00000001;

/** The PowerShell script: set the flag, report "awake", wait for stdin to close, clear it. */
export function holderScript() {
  const flags = (ES_CONTINUOUS | ES_SYSTEM_REQUIRED) >>> 0;
  return [
    "$sig = '[DllImport(\"kernel32.dll\")] public static extern uint SetThreadExecutionState(uint f);'",
    "$k = Add-Type -MemberDefinition $sig -Name Power -Namespace KeepAwake -PassThru",
    `if ($k::SetThreadExecutionState(${flags}) -eq 0) { exit 2 }`,
    "[Console]::Out.WriteLine('awake'); [Console]::Out.Flush()",
    "[void][Console]::In.ReadToEnd()",
    `[void]$k::SetThreadExecutionState(${ES_CONTINUOUS >>> 0})`,
  ].join("; ");
}

/** Start holding the PC awake; returns release() (safe to call twice). */
export function keepAwake({ platform = process.platform, start = spawn } = {}) {
  if (platform !== "win32") return { release() {}, ready: Promise.resolve(false) };
  const child = start(
    "powershell.exe",
    ["-NoProfile", "-NonInteractive", "-Command", holderScript()],
    { stdio: ["pipe", "pipe", "ignore"], windowsHide: true },
  );
  const ready = new Promise((resolve) => {
    child.stdout?.once("data", (chunk) => resolve(String(chunk).includes("awake")));
    child.once("exit", () => resolve(false));
    child.once("error", () => resolve(false));
  });
  let released = false;
  return {
    ready,
    release() {
      if (released) return;
      released = true;
      child.stdin?.end();
    },
  };
}
