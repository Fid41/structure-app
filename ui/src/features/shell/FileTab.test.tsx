// The File tab (spec 28; was the File menu, unit 3.5g-1), file shortcuts and title bar: the
// native menu and its accelerators are gone on Windows and Linux, so the renderer handles them.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import { chooseFileMenu } from "../../test/fileMenu";
import { openRibbonTab } from "../../test/tabs";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { resetErrorStore, useErrorStore } from "../errors/errorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { reloadAppSettings } from "../settings/appSettings";
import { AppShell } from "./AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "./layoutStore";

const JOB = "C:\\Projects\\job.mtsd";
const OTHER = "C:\\Projects\\other.mtsd";
const COPY = "C:\\Projects\\copy.mtsd";
let engine: ReturnType<typeof installFakeProjectEngine>;

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  resetErrorStore();
  resetProjectStore();
  useGridsStoreysStore.getState().clear();
  reloadAppSettings();
  engine = installFakeProjectEngine();
  engine.addFile(JOB, { name: "Block A" });
  engine.addFile(OTHER, { name: "Block B" });
});

afterEach(() => {
  delete window.appWindow;
  uninstallFakeProjectEngine();
});

async function renderWith(path: string | null) {
  if (path !== null) await act(() => useProjectStore.getState().openProject(path));
  render(<AppShell />, { wrapper: AppProviders });
}

function fileTools(): HTMLElement {
  openRibbonTab("File");
  return screen.getByRole("toolbar", { name: "File tools" });
}
const commandsIn = (tools: HTMLElement, group: string) =>
  within(within(tools).getByRole("group", { name: group }))
    .getAllByRole("button")
    .map((b) => b.textContent);

const titleBar = () => document.querySelector("[data-drag-region]") as HTMLElement;
const posts = () => engine.calls.filter((c) => c.method === "POST").map((c) => c.path);
const press = (
  key: string,
  extra: Partial<KeyboardEventInit> = {},
  target: Element | Window = window,
) => fireEvent.keyDown(target, { key, ctrlKey: true, ...extra });

describe("File tab", () => {
  it("is the first tab; its groups hold the file actions with their shortcuts", async () => {
    window.appWindow = {
      platform: "win32",
      setOverlay: () => Promise.resolve(true),
      quit: () => Promise.resolve(),
    };
    await renderWith(JOB);
    const tabRow = screen.getByTestId("tab-bar");
    expect(within(tabRow).getAllByRole("tab")[0]).toHaveTextContent("File");
    const tools = fileTools();
    expect(
      within(tools)
        .getAllByRole("group")
        .map((g) => g.getAttribute("aria-label")),
    ).toEqual(["Project", "Exchange", "Setup", "Exit"]);
    expect(commandsIn(tools, "Project")).toEqual([
      "New project…",
      "Open…",
      "Save",
      "Save As…",
      "Recover…",
      "Close project",
      "Recent projects",
    ]);
    expect(commandsIn(tools, "Exchange")).toEqual(["Underlay…", "Calc sheet PDF"]);
    expect(commandsIn(tools, "Setup")).toEqual(["Project settings", "Settings…"]);
    const keys = (name: string) =>
      within(tools).getByRole("button", { name }).getAttribute("aria-keyshortcuts");
    expect(keys("New project…")).toBe("Control+N");
    expect(keys("Open…")).toBe("Control+O");
    expect(keys("Save")).toBe("Control+S");
    expect(keys("Save As…")).toBe("Control+Shift+S");
    expect(keys("Settings…")).toBe("Control+,");
    // Settings… opens the Settings window (unit 3.5g-3).
    fireEvent.click(within(tools).getByRole("button", { name: "Settings…" }));
    expect(await screen.findByRole("dialog", { name: "Settings" })).toBeInTheDocument();
  });

  it("without a project File is shown; Save, Save As and Close project say why", async () => {
    await renderWith(null);
    const tools = screen.getByRole("toolbar", { name: "File tools" });
    for (const name of ["Save", "Save As…", "Close project"])
      expect(within(tools).getByRole("button", { name })).toBeDisabled();
    expect(within(tools).getByRole("button", { name: "Open…" })).toBeEnabled();
    // Nothing to import into without a project (the calc sheet PDF of a quick beam stays);
    // desktop-only Exit absent in a browser.
    expect(
      within(tools)
        .getAllByRole("group")
        .map((g) => g.getAttribute("aria-label")),
    ).toEqual(["Project", "Exchange", "Setup"]);
    expect(within(tools).getByRole("button", { name: "Calc sheet PDF" })).toBeDisabled();
  });

  it("Save writes the project; Save As continues in the new file, which tops Recent", async () => {
    await renderWith(JOB);
    await chooseFileMenu("Save");
    await waitFor(() => expect(posts()).toContain("/api/v1/project/save"));
    engine.bridge.chooseNew.mockResolvedValueOnce({ chosen: true, path: COPY, overwrite: false });
    await chooseFileMenu(/Save As/);
    await waitFor(() => expect(useProjectStore.getState().opened?.path).toBe(COPY));
    expect(engine.bridge.chooseNew).toHaveBeenCalledWith("Block A", "save-as");
    expect(engine.callsTo("/api/v1/project/save-as")[0]?.body).toEqual({
      path: COPY,
      overwrite: false,
    });
    expect(useProjectStore.getState().recent[0]?.path).toBe(COPY);
  });

  it("a cancelled Save As changes nothing; a refused one goes to the Errors panel", async () => {
    await renderWith(JOB);
    await chooseFileMenu(/Save As/);
    await waitFor(() => expect(engine.bridge.chooseNew).toHaveBeenCalled());
    expect(engine.callsTo("/api/v1/project/save-as")).toEqual([]);
    engine.bridge.chooseNew.mockResolvedValueOnce({ chosen: true, path: OTHER, overwrite: false });
    await chooseFileMenu(/Save As/);
    await waitFor(() =>
      expect(
        useErrorStore
          .getState()
          .errors.filter((e) => e.source === "Project")
          .map((e) => e.message),
      ).toEqual(["other.mtsd already exists"]),
    );
    expect(useProjectStore.getState().opened?.path).toBe(JOB);
  });

  it("Open… closes the open project only once another file is chosen", async () => {
    await renderWith(JOB);
    await chooseFileMenu(/Open/); // cancelled in the fake dialog
    await waitFor(() => expect(engine.bridge.chooseToOpen).toHaveBeenCalledWith("open"));
    expect(posts()).not.toContain("/api/v1/project/close");
    engine.bridge.chooseToOpen.mockResolvedValueOnce({ chosen: true, path: OTHER });
    await chooseFileMenu(/Open/);
    await waitFor(() => expect(useProjectStore.getState().opened?.path).toBe(OTHER));
    // (opening also runs the model check: spec 12 step 2)
    const projectPosts = posts().filter((p) => p.startsWith("/api/v1/project/"));
    expect(projectPosts.slice(-2)).toEqual(["/api/v1/project/close", "/api/v1/project/open"]);
  });

  it("Recent projects opens one; New project… closes the open one and shows the setup", async () => {
    await renderWith(JOB);
    fireEvent.keyDown(within(fileTools()).getByRole("button", { name: "Recent projects" }), {
      key: "Enter",
    });
    const recent = await screen.findByRole("menu");
    fireEvent.click(within(recent).getByRole("menuitem", { name: "Block A" }));
    await waitFor(() => expect(posts().at(-1)).toBe("/api/v1/project/open"));
    await chooseFileMenu(/New project/);
    await waitFor(() => expect(useProjectStore.getState().opened).toBeNull());
    expect(useLayoutStore.getState().mainView).toBe("newProject");
    expect(await screen.findByRole("region", { name: "New project" })).toBeInTheDocument();
  });

  it("Recover… picks a snapshot and recovers it", async () => {
    await renderWith(null);
    engine.bridge.chooseToOpen.mockResolvedValueOnce({ chosen: true, path: JOB });
    engine.recovery.set(JOB, {
      lock: "crashed",
      backups: [{ name: "job-20261120T090000000000Z.mtsd", saved_at: "2026-11-20T09:00:00Z" }],
    });
    await chooseFileMenu(/Recover/);
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: /Recover/ }));
    await waitFor(() => expect(useProjectStore.getState().opened?.path).toBe(JOB));
    expect(engine.callsTo("/api/v1/project/recover")[0]?.body).toEqual({
      path: JOB,
      backup: "job-20261120T090000000000Z.mtsd",
    });
  });

  it("Close project closes; Exit asks the main process to quit (desktop only)", async () => {
    const quit = vi.fn(() => Promise.resolve());
    window.appWindow = { platform: "win32", setOverlay: () => Promise.resolve(true), quit };
    await renderWith(JOB);
    await chooseFileMenu("Close project");
    await waitFor(() => expect(useProjectStore.getState().opened).toBeNull());
    await chooseFileMenu("Exit");
    expect(quit).toHaveBeenCalledOnce();
  });
});

describe("file shortcuts without the native menu", () => {
  it("Ctrl+S saves, Ctrl+Shift+S saves as, even from a text field", async () => {
    await renderWith(JOB);
    const field = document.createElement("input");
    document.body.append(field);
    press("s", {}, field);
    await waitFor(() => expect(posts()).toContain("/api/v1/project/save"));
    engine.bridge.chooseNew.mockResolvedValueOnce({ chosen: true, path: COPY, overwrite: false });
    press("S", { shiftKey: true }, field);
    await waitFor(() => expect(useProjectStore.getState().opened?.path).toBe(COPY));
    field.remove();
  });

  it("Ctrl+O and Ctrl+N act outside text fields only", async () => {
    await renderWith(JOB);
    const field = document.createElement("input");
    document.body.append(field);
    press("o", {}, field);
    press("n", {}, field);
    expect(engine.bridge.chooseToOpen).not.toHaveBeenCalled();
    expect(useLayoutStore.getState().mainView).not.toBe("newProject");
    field.remove();
    press("o");
    await waitFor(() => expect(engine.bridge.chooseToOpen).toHaveBeenCalledWith("open"));
    press("n");
    await waitFor(() => expect(useLayoutStore.getState().mainView).toBe("newProject"));
  });

  it("Ctrl+C, Ctrl+V and Ctrl+A are left to the text fields", async () => {
    await renderWith(JOB);
    for (const key of ["c", "v", "a", "x"]) {
      const event = new KeyboardEvent("keydown", { key, ctrlKey: true, cancelable: true });
      window.dispatchEvent(event);
      expect(event.defaultPrevented).toBe(false);
    }
  });
});

describe("title bar", () => {
  it("is the drag region with the app mark, project name, code badge, undo/redo and theme", async () => {
    await renderWith(JOB);
    const bar = titleBar();
    expect(bar).toHaveAttribute("data-drag-region");
    expect(within(bar).getByRole("heading", { name: "Block A" })).toBeInTheDocument();
    expect(within(bar).getByRole("group", { name: "Undo and redo" })).toBeInTheDocument();
    expect(within(bar).getByRole("button", { name: /theme/i })).toBeInTheDocument();
    expect(within(bar).queryByRole("button", { name: "Close project" })).toBeNull();
  });

  it("sends the theme's surface and text colours to the window overlay on each change", async () => {
    const setOverlay = vi.fn(() => Promise.resolve(true));
    window.appWindow = { platform: "win32", setOverlay, quit: () => Promise.resolve() };
    const root = document.documentElement.style;
    root.setProperty("--token-bg-surface", "#ffffff");
    root.setProperty("--token-text-primary", "#14181c");
    await renderWith(null);
    await waitFor(() =>
      expect(setOverlay).toHaveBeenLastCalledWith({ color: "#ffffff", symbolColor: "#14181c" }),
    );
    root.setProperty("--token-bg-surface", "#171c20");
    root.setProperty("--token-text-primary", "#e6e9ec");
    fireEvent.click(within(titleBar()).getByRole("button", { name: /theme/i }));
    await waitFor(() =>
      expect(setOverlay).toHaveBeenLastCalledWith({ color: "#171c20", symbolColor: "#e6e9ec" }),
    );
    root.removeProperty("--token-bg-surface");
    root.removeProperty("--token-text-primary");
  });
});
