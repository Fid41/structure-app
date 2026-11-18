// Port check for `npm run dev`: if the Vite port is taken, say so plainly (which process,
// and the command that stops it) instead of letting Vite fail with a stack trace.
import { execFileSync } from "node:child_process";
import net from "node:net";

const CONNECT_TIMEOUT_MS = 300;

/** True if something accepts connections on `port` (IPv4 or IPv6 loopback). */
export async function portInUse(port) {
  const accepts = (host) =>
    new Promise((resolve) => {
      const socket = net.connect({ port, host });
      const done = (result) => {
        socket.destroy();
        resolve(result);
      };
      socket.setTimeout(CONNECT_TIMEOUT_MS, () => done(false));
      socket.once("connect", () => done(true));
      socket.once("error", () => done(false));
    });
  const [v4, v6] = await Promise.all([accepts("127.0.0.1"), accepts("::1")]);
  return v4 || v6;
}

/** The PID listening on `port` in `netstat -ano` output (Windows; IPv4 and IPv6), or null. */
export function pidFromNetstat(output, port) {
  for (const line of output.split(/\r?\n/)) {
    const cols = line.trim().split(/\s+/);
    // Proto  Local Address  Foreign Address  State  PID
    if (cols.length >= 5 && cols[3] === "LISTENING" && cols[1]?.endsWith(`:${port}`)) {
      const pid = Number(cols[4]);
      if (Number.isInteger(pid) && pid > 0) return pid;
    }
  }
  return null;
}

/** The PID listening on `port`, or null when it cannot be found. */
export function listeningPid(port, platform = process.platform) {
  try {
    if (platform === "win32") {
      const output = execFileSync("netstat", ["-ano"], { encoding: "utf8" });
      return pidFromNetstat(output, port);
    }
    const output = execFileSync("lsof", ["-ti", `tcp:${port}`, "-sTCP:LISTEN"], {
      encoding: "utf8",
    });
    const pid = Number(output.trim().split(/\s+/)[0]);
    return Number.isInteger(pid) && pid > 0 ? pid : null;
  } catch {
    return null;
  }
}

/** The message printed when the port is taken. */
export function portBusyMessage(port, pid, platform = process.platform) {
  let command;
  if (pid === null) {
    command =
      platform === "win32"
        ? `Get-NetTCPConnection -LocalPort ${port} -State Listen | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }`
        : `kill $(lsof -ti tcp:${port} -sTCP:LISTEN)`;
  } else {
    command = platform === "win32" ? `taskkill /PID ${pid} /T /F` : `kill ${pid}`;
  }
  const owner = pid === null ? "" : ` (PID ${pid})`;
  return `Port ${port} in use${owner}: another dev server is running; close it or run: ${command}`;
}
