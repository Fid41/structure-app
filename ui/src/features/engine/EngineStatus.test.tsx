import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EngineStatus } from "./EngineStatus";

const connection = { port: 50123, token: "abc" };

function installBridge(value: typeof connection | null): void {
  window.engine = { getConnection: () => Promise.resolve(value) };
}

afterEach(() => {
  delete window.engine;
  vi.unstubAllGlobals();
});

describe("EngineStatus", () => {
  it("shows connected when health answers 200, sending the token", async () => {
    installBridge(connection);
    const body = JSON.stringify({ status: "ok", version: "0.1.0" });
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(new Response(body, { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    render(<EngineStatus />);

    expect(await screen.findByText("✓ Engine connected")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith("http://127.0.0.1:50123/api/v1/health", {
      method: "GET",
      headers: { "X-Engine-Token": "abc" },
    });
  });

  it("shows not responding when the engine rejects the token", async () => {
    installBridge(connection);
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>().mockResolvedValue(new Response("", { status: 401 })),
    );

    render(<EngineStatus />);

    expect(await screen.findByText("✗ Engine not responding")).toBeInTheDocument();
  });

  it("shows not responding when the health request fails", async () => {
    installBridge(connection);
    vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockRejectedValue(new TypeError("refused")));

    render(<EngineStatus />);

    expect(await screen.findByText("✗ Engine not responding")).toBeInTheDocument();
  });

  it("shows not responding when the engine failed to start", async () => {
    installBridge(null);

    render(<EngineStatus />);

    expect(await screen.findByText("✗ Engine not responding")).toBeInTheDocument();
  });

  it("shows not responding outside Electron (no bridge)", async () => {
    render(<EngineStatus />);

    expect(await screen.findByText("✗ Engine not responding")).toBeInTheDocument();
  });
});
