import { afterEach, describe, expect, it, vi } from "vitest";
import { EngineRequestError, engineGet } from "./client";

const connection = { port: 50123, token: "abc" };

function installBridge(value: typeof connection | null): void {
  window.engine = { getConnection: () => Promise.resolve(value) };
}

afterEach(() => {
  delete window.engine;
  vi.unstubAllGlobals();
});

describe("engineGet", () => {
  it("calls 127.0.0.1 on the bridge port with the token and returns the JSON body", async () => {
    installBridge(connection);
    const body = { status: "ok", version: "0.1.0" };
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(new Response(JSON.stringify(body), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(engineGet("/api/v1/health")).resolves.toEqual(body);
    expect(fetchMock).toHaveBeenCalledWith("http://127.0.0.1:50123/api/v1/health", {
      method: "GET",
      headers: { "X-Engine-Token": "abc" },
    });
  });

  it("throws EngineRequestError with the status when the engine rejects the request", async () => {
    installBridge(connection);
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>().mockResolvedValue(new Response("", { status: 401 })),
    );

    const error = await engineGet("/api/v1/health").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(EngineRequestError);
    expect((error as EngineRequestError).status).toBe(401);
  });

  it("throws EngineRequestError without calling fetch when there is no connection", async () => {
    installBridge(null);
    const fetchMock = vi.fn<typeof fetch>();
    vi.stubGlobal("fetch", fetchMock);

    await expect(engineGet("/api/v1/health")).rejects.toBeInstanceOf(EngineRequestError);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
