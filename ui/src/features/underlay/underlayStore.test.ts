// The underlay dialog's store against the recorded engine session
// (engine/tests/api/test_ui_fixture_underlay.py): every request is checked against the
// recorded one, and the store shows exactly what the engine answered.
import { act, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { installUnderlayReplay, recorded, UNDERLAY_STEPS } from "../../test/fakeGridsEngine";
import { useErrorStore } from "../errors/errorStore";
import { resetUnderlayStore, useUnderlayStore } from "./underlayStore";

const step = (name: string) => recorded(name, UNDERLAY_STEPS);
let replay: ReturnType<typeof installUnderlayReplay>;
let choose: ReturnType<typeof vi.fn>;

/** jsdom has no Path2D; the preview geometry only needs the path calls. */
class FakePath {
  moveTo() {}
  lineTo() {}
  closePath() {}
}

beforeEach(() => {
  installFakeProjectEngine();
  replay = installUnderlayReplay("load");
  vi.stubGlobal("Path2D", FakePath);
  choose = vi.fn();
  window.underlayFiles = { chooseDrawing: choose as never };
  resetUnderlayStore();
  useErrorStore.getState().clearAll();
});

afterEach(() => {
  resetUnderlayStore();
  delete window.underlayFiles;
  uninstallFakeProjectEngine();
});

const chooses = (path: string) => choose.mockResolvedValueOnce({ chosen: true, path });
const sent = () => replay.calls.map((c) => [c.method, c.path, c.body]);
const asSent = (...names: string[]) =>
  names.map((n) => [step(n).method, step(n).route, step(n).body]);
const state = () => useUnderlayStore.getState();

describe("underlay store", () => {
  it("inspects the chosen file, polls the job until done and loads its preview", async () => {
    replay = installUnderlayReplay("dwg"); // the second recorded inspect of plan.dxf
    chooses("C:/drawings/plan.dxf");
    act(() => state().open({ kind: "import" }));
    await act(() => state().chooseFile());
    expect(state().job).toEqual(step("inspect-done").response);
    await waitFor(() => expect(state().preview?.key).toBe("I1"));
    expect([...new Set(state().preview?.prepared.chunks.map((c) => c.layer))].sort()).toEqual([
      1, 2, 4,
    ]);
    expect(sent()).toEqual(asSent("inspect", "inspect-done", "inspect-geometry"));
    expect(useErrorStore.getState().errors).toEqual([]);
  });

  it("a DWG gets the engine's Save As DXF guidance in the Errors panel", async () => {
    chooses("C:/drawings/plan.dwg");
    act(() => state().open({ kind: "import" }));
    await act(() => state().chooseFile());
    expect(state().job).toBeNull();
    expect(useErrorStore.getState().errors.map((e) => [e.source, e.message])).toEqual([
      ["Underlay", "plan.dwg is a DWG file: DWG is not supported yet; use Save As DXF in AutoCAD"],
    ]);
  });

  it("a cancelled file choice sends nothing", async () => {
    choose.mockResolvedValueOnce({ chosen: false });
    act(() => state().open({ kind: "import" }));
    await act(() => state().chooseFile());
    expect(sent()).toEqual([]);
    expect(state().job).toBeNull();
  });

  it("a file without units waits; choosing the units processes the held drawing, no second read", async () => {
    chooses("C:/drawings/nounits.dxf");
    act(() => state().open({ kind: "import" }));
    await act(() => state().chooseFile());
    expect(state().job?.state).toBe("needs_units");
    expect(state().preview).toBeNull();
    await act(() => state().setUnits("mm"));
    expect(state().job).toEqual(step("no-units-mm-done").response);
    await waitFor(() => expect(state().preview?.key).toBe("I2"));
    // One inspect only: the units go to the held job.
    expect(sent()).toEqual(
      asSent("no-units", "no-units-done", "no-units-mm", "no-units-mm-done", "no-units-geometry"),
    );
  });

  it("Cancel stops a running job and no further poll is sent", async () => {
    chooses("C:/drawings/plan.dxf");
    act(() => state().open({ kind: "import" }));
    const choosing = state().chooseFile();
    await waitFor(() => expect(state().job?.state).toBe("running"));
    await act(() => state().cancelJob());
    await act(() => choosing);
    expect(state().job).toEqual(step("cancel").response);
    // Let a poll interval pass: the old poll must not fire.
    await new Promise((resolve) => setTimeout(resolve, 300));
    expect(sent()).toEqual(asSent("cancel-start", "cancel"));
  });

  it("closing the dialog while a job runs cancels it and clears the dialog", async () => {
    chooses("C:/drawings/plan.dxf");
    act(() => state().open({ kind: "import" }));
    const choosing = state().chooseFile();
    await waitFor(() => expect(state().job?.state).toBe("running"));
    await act(() => state().close());
    await act(() => choosing);
    expect(state()).toMatchObject({ mode: null, job: null, preview: null });
    await new Promise((resolve) => setTimeout(resolve, 300));
    expect(sent()).toEqual(asSent("cancel-start", "cancel"));
  });

  it("edit mode loads the stored drawing's geometry", async () => {
    act(() => state().open({ kind: "edit", underlayId: "U1", drawingId: "D2" }));
    await waitFor(() => expect(state().preview?.key).toBe("D2"));
    expect(sent()).toEqual(asSent("drawing-geometry"));
  });
});
