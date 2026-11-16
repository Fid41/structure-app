import { createServer } from "node:net";
import path from "node:path";
import { describe, expect, it, vi } from "vitest";
import {
  closeProject,
  CLOSE_PROJECT_TIMEOUT_MS,
  createToken,
  EngineStartError,
  findFreePort,
  healthUrl,
  killCommand,
  resolveEngineCommand,
  TOKEN_HEADER,
  waitForHealth,
} from "./process.js";

const connection = { port: 50123, token: "abc" };
const fast = { timeoutMs: 200, intervalMs: 10 };

describe("findFreePort", () => {
  it("returns a port that can be bound on 127.0.0.1", async () => {
    const port = await findFreePort();
    expect(port).toBeGreaterThan(0);
    const server = createServer();
    await new Promise<void>((resolve, reject) => {
      server.on("error", reject);
      server.listen(port, "127.0.0.1", resolve);
    });
    await new Promise((resolve) => server.close(resolve));
  });
});

describe("createToken", () => {
  it("is 64 hex characters and different each time", () => {
    const token = createToken();
    expect(token).toMatch(/^[0-9a-f]{64}$/);
    expect(createToken()).not.toBe(token);
  });
});

describe("resolveEngineCommand", () => {
  it("runs the venv Python with port, token and the stdin watchdog", () => {
    const cmd = resolveEngineCommand("/repo", "win32", connection);
    expect(cmd.command).toBe(path.join("/repo", "engine", ".venv", "Scripts", "python.exe"));
    expect(cmd.cwd).toBe(path.join("/repo", "engine"));
    expect(cmd.args).toEqual([
      "-m",
      "engine",
      "--port",
      "50123",
      "--token",
      "abc",
      "--exit-on-stdin-close",
    ]);
  });

  it("uses bin/python off Windows", () => {
    const cmd = resolveEngineCommand("/repo", "linux", connection);
    expect(cmd.command).toBe(path.join("/repo", "engine", ".venv", "bin", "python"));
  });
});

describe("waitForHealth", () => {
  it("resolves once health answers 200, sending the token", async () => {
    const fetchFn = vi
      .fn<typeof fetch>()
      .mockRejectedValueOnce(new Error("ECONNREFUSED"))
      .mockResolvedValue(new Response("{}", { status: 200 }));
    await waitForHealth(connection, { ...fast, fetchFn });
    expect(fetchFn).toHaveBeenCalledTimes(2);
    const [url, init] = fetchFn.mock.calls[1] ?? [];
    expect(url).toBe(healthUrl(50123));
    expect(init?.headers).toEqual({ [TOKEN_HEADER]: "abc" });
  });

  it("times out if health never answers 200", async () => {
    const fetchFn = vi.fn<typeof fetch>().mockResolvedValue(new Response("", { status: 401 }));
    await expect(waitForHealth(connection, { ...fast, fetchFn })).rejects.toThrow(
      EngineStartError,
    );
  });

  it("stops early when the engine process has exited", async () => {
    const fetchFn = vi.fn<typeof fetch>();
    await expect(
      waitForHealth(connection, { ...fast, fetchFn, signal: AbortSignal.abort() }),
    ).rejects.toThrow(/exited/);
    expect(fetchFn).not.toHaveBeenCalled();
  });
});

describe("killCommand", () => {
  it("kills the whole process tree on Windows", () => {
    expect(killCommand(42, "win32")).toMatchObject({
      command: "taskkill",
      args: ["/PID", "42", "/T", "/F"],
    });
  });

  it("uses a normal signal elsewhere", () => {
    expect(killCommand(42, "linux")).toBeNull();
  });
});

describe("closeProject", () => {
  it("posts to the close route with the token", async () => {
    const fetchFn = vi.fn<typeof fetch>().mockResolvedValue(new Response("{}", { status: 200 }));
    await expect(closeProject(connection, { fetchFn })).resolves.toBe(true);
    const [url, init] = fetchFn.mock.calls[0] ?? [];
    expect(url).toBe("http://127.0.0.1:50123/api/v1/project/close");
    expect(init?.method).toBe("POST");
    expect(init?.headers).toEqual({ [TOKEN_HEADER]: "abc" });
    expect(init?.signal).toBeInstanceOf(AbortSignal);
  });

  it("resolves false when the engine refuses or cannot save", async () => {
    const fetchFn = vi.fn<typeof fetch>().mockResolvedValue(new Response("{}", { status: 422 }));
    await expect(closeProject(connection, { fetchFn })).resolves.toBe(false);
  });

  it("never throws when the engine is gone", async () => {
    const fetchFn = vi.fn<typeof fetch>().mockRejectedValue(new Error("ECONNREFUSED"));
    await expect(closeProject(connection, { fetchFn })).resolves.toBe(false);
  });

  it("gives up after the timeout", async () => {
    const fetchFn = vi.fn<typeof fetch>((_url, init) => {
      return new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => reject(new Error("aborted")));
      });
    });
    const started = Date.now();
    await expect(closeProject(connection, { fetchFn, timeoutMs: 50 })).resolves.toBe(false);
    expect(Date.now() - started).toBeLessThan(1_000);
    expect(CLOSE_PROJECT_TIMEOUT_MS).toBe(2_000);
  });
});
