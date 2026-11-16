import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useErrorStore } from "../errors/errorStore";
import { SaveStatusText, saveStatusLabel, savedTimeText } from "./SaveStatusText";
import { SAVE_STATUS_POLL_MS, type SaveStatus } from "./useSaveStatus";

const connection = { port: 50123, token: "abc" };
const SAVED_AT = "2026-11-16T12:04:10+00:00";

function answer(body: SaveStatus): Response {
  return new Response(JSON.stringify(body), { status: 200 });
}

/** Let the pending poll (and its promise chain) finish. */
async function flush(ms = 0): Promise<void> {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

beforeEach(() => {
  vi.useFakeTimers();
  window.engine = { getConnection: () => Promise.resolve(connection) };
  useErrorStore.getState().clearAll();
});

afterEach(() => {
  vi.useRealTimers();
  delete window.engine;
  vi.unstubAllGlobals();
});

describe("saveStatusLabel", () => {
  it("names every engine state with a glyph", () => {
    expect(saveStatusLabel(null)).toBe("– No project open");
    expect(saveStatusLabel({ state: "closed" })).toBe("– No project open");
    expect(saveStatusLabel({ state: "pending", saved_at: SAVED_AT })).toBe("⟳ Saving…");
    expect(saveStatusLabel({ state: "saving" })).toBe("⟳ Saving…");
    expect(saveStatusLabel({ state: "saved", saved_at: SAVED_AT })).toBe(
      `Saved ✓ ${savedTimeText(SAVED_AT)}`,
    );
    expect(saveStatusLabel({ state: "error", message: "disk full" })).toBe("✗ Autosave failed");
  });

  it("prints the local time as HH:MM", () => {
    const local = new Date(2026, 10, 16, 9, 5, 59);
    expect(savedTimeText(local.toISOString())).toBe("09:05");
  });
});

describe("SaveStatusText", () => {
  it("polls the engine status with the token and follows it", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(answer({ state: "pending", saved_at: SAVED_AT }))
      .mockResolvedValueOnce(answer({ state: "saving", saved_at: SAVED_AT }))
      .mockResolvedValue(answer({ state: "saved", saved_at: SAVED_AT }));
    vi.stubGlobal("fetch", fetchMock);

    render(<SaveStatusText />);
    await flush();
    const item = screen.getByRole("status", { name: "Autosave" });
    expect(item).toHaveTextContent("⟳ Saving…");
    await flush(SAVE_STATUS_POLL_MS);
    expect(item).toHaveTextContent("⟳ Saving…");
    await flush(SAVE_STATUS_POLL_MS);
    expect(item).toHaveTextContent(`Saved ✓ ${savedTimeText(SAVED_AT)}`);
    expect(fetchMock).toHaveBeenCalledWith("http://127.0.0.1:50123/api/v1/project/status", {
      method: "GET",
      headers: { "X-Engine-Token": "abc" },
    });
  });

  it("reports a failure to the Errors panel once and clears it after a save", async () => {
    const failed = answer({ state: "error", message: "Autosave failed: disk full" });
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(failed)
      .mockResolvedValueOnce(answer({ state: "error", message: "Autosave failed: disk full" }))
      .mockResolvedValue(answer({ state: "saved", saved_at: SAVED_AT }));
    vi.stubGlobal("fetch", fetchMock);

    render(<SaveStatusText />);
    await flush();
    const item = screen.getByRole("status", { name: "Autosave" });
    expect(item).toHaveTextContent("✗ Autosave failed");
    expect(item).toHaveAttribute("title", "Autosave failed: disk full");
    expect(useErrorStore.getState().errors.map((e) => [e.source, e.message])).toEqual([
      ["Autosave", "Autosave failed: disk full"],
    ]);
    await flush(SAVE_STATUS_POLL_MS); // same failure again: not reported twice
    expect(useErrorStore.getState().errors).toHaveLength(1);
    await flush(SAVE_STATUS_POLL_MS);
    expect(item).toHaveTextContent("Saved ✓");
    expect(useErrorStore.getState().errors).toEqual([]);
  });

  it("shows no project when the engine is not reachable", async () => {
    vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockRejectedValue(new Error("ECONNREFUSED")));
    render(<SaveStatusText />);
    await flush();
    expect(screen.getByRole("status", { name: "Autosave" })).toHaveTextContent("– No project open");
    expect(useErrorStore.getState().errors).toEqual([]);
  });
});
