import { afterEach, describe, expect, it, vi } from "vitest";
import {
  EngineRequestError,
  engineGet,
  engineGetAt,
  enginePost,
  enginePostPdf,
  errorDetail,
} from "./client";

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

describe("engineGetAt", () => {
  it("fills the path parameters and returns the typed JSON body", async () => {
    installBridge(connection);
    const body = { format: 1, scale_mm: 0.1, layers: [], polylines: [], texts: [] };
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(new Response(JSON.stringify(body), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      engineGetAt("/api/v1/project/underlays/drawings/{drawing_id}/geometry", {
        drawing_id: "D1",
      }),
    ).resolves.toEqual(body);
    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:50123/api/v1/project/underlays/drawings/D1/geometry",
      { method: "GET", headers: { "X-Engine-Token": "abc" } },
    );
  });

  it("throws the engine's message on failure", async () => {
    installBridge(connection);
    vi.stubGlobal(
      "fetch",
      vi
        .fn<typeof fetch>()
        .mockResolvedValue(
          new Response(JSON.stringify({ detail: "no underlay drawing D9" }), { status: 404 }),
        ),
    );
    const error = await engineGetAt("/api/v1/project/underlays/drawings/{drawing_id}/geometry", {
      drawing_id: "D9",
    }).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(EngineRequestError);
    expect((error as EngineRequestError).message).toBe("no underlay drawing D9");
    expect((error as EngineRequestError).status).toBe(404);
  });
});

describe("enginePost", () => {
  const request = { element_id: "B1" } as Parameters<typeof enginePost<"/api/v1/quick/beam">>[1];

  it("posts the JSON body with the token and returns the JSON body", async () => {
    installBridge(connection);
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(new Response(JSON.stringify({ element_id: "B1" }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(enginePost("/api/v1/quick/beam", request)).resolves.toEqual({ element_id: "B1" });
    expect(fetchMock).toHaveBeenCalledWith("http://127.0.0.1:50123/api/v1/quick/beam", {
      method: "POST",
      headers: { "X-Engine-Token": "abc", "Content-Type": "application/json" },
      body: JSON.stringify(request),
    });
  });

  it("throws EngineRequestError with the engine's 422 message", async () => {
    installBridge(connection);
    const detail = { detail: "dead and imposed UDLs need one value per span (3)" };
    vi.stubGlobal(
      "fetch",
      vi
        .fn<typeof fetch>()
        .mockResolvedValue(new Response(JSON.stringify(detail), { status: 422 })),
    );

    const error = await enginePost("/api/v1/quick/beam", request).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(EngineRequestError);
    expect((error as EngineRequestError).status).toBe(422);
    expect((error as EngineRequestError).message).toBe(detail.detail);
  });

  it("falls back to the status when the body has no message", async () => {
    installBridge(connection);
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>().mockResolvedValue(new Response("oops", { status: 500 })),
    );

    await expect(enginePost("/api/v1/quick/beam", request)).rejects.toThrow(
      "POST /api/v1/quick/beam failed with 500",
    );
  });

  it("throws without calling fetch when there is no connection", async () => {
    installBridge(null);
    const fetchMock = vi.fn<typeof fetch>();
    vi.stubGlobal("fetch", fetchMock);

    await expect(enginePost("/api/v1/quick/beam", request)).rejects.toBeInstanceOf(
      EngineRequestError,
    );
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe("enginePostPdf", () => {
  const body = { beam: { element_id: "B1" } } as Parameters<
    typeof enginePostPdf<"/api/v1/reports/calc-sheet">
  >[1];
  const URL = "http://127.0.0.1:50123/api/v1/reports/calc-sheet";

  it("posts the JSON body with the token and returns the PDF bytes", async () => {
    installBridge(connection);
    const pdf = new TextEncoder().encode("%PDF-1.4 test");
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(
        new Response(pdf, { status: 200, headers: { "Content-Type": "application/pdf" } }),
      );
    vi.stubGlobal("fetch", fetchMock);

    const bytes = await enginePostPdf("/api/v1/reports/calc-sheet", body);
    expect(bytes).toBeInstanceOf(Uint8Array);
    expect(Array.from(bytes)).toEqual(Array.from(pdf));
    expect(fetchMock).toHaveBeenCalledWith(URL, {
      method: "POST",
      headers: { "X-Engine-Token": "abc", "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  });

  it("throws EngineRequestError with the engine's 422 message", async () => {
    installBridge(connection);
    const detail = { detail: "Supports: the beam is unstable" };
    vi.stubGlobal(
      "fetch",
      vi
        .fn<typeof fetch>()
        .mockResolvedValue(new Response(JSON.stringify(detail), { status: 422 })),
    );

    await expect(enginePostPdf("/api/v1/reports/calc-sheet", body)).rejects.toThrow(detail.detail);
  });
});

describe("errorDetail", () => {
  it("joins FastAPI validation errors with their field", () => {
    const body = {
      detail: [
        { loc: ["body", "b_mm"], msg: "Input should be greater than 0" },
        { loc: ["body", "tension_bars", "span1"], msg: "String should match pattern" },
      ],
    };
    expect(errorDetail(body)).toBe(
      "b_mm: Input should be greater than 0; tension_bars.span1: String should match pattern",
    );
  });

  it("returns null for a body without a detail", () => {
    expect(errorDetail(null)).toBeNull();
    expect(errorDetail({ other: 1 })).toBeNull();
    expect(errorDetail({ detail: [{ nope: 1 }] })).toBeNull();
  });
});
