// Settings window (unit 3.5g-3): app settings (this computer) and project settings (through
// the engine), how it opens, the theme, new-project defaults and the Start screen on launch.
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import { chooseFileMenu } from "../../test/fileMenu";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { installMatchMedia } from "../../test/matchMedia";
import { openTab } from "../../test/tabs";
import { resetErrorStore, useErrorStore } from "../errors/errorStore";
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { resetProjectStore, useProjectStore } from "../project/projectStore";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import {
  APP_DEFAULTS,
  APP_SETTINGS_STORAGE_KEY,
  reloadAppSettings,
  type AppSettings,
} from "./appSettings";

const JOB = "C:\\Projects\\job.mtsd";
const NEW = "C:\\Projects\\new.mtsd";
let engine: ReturnType<typeof installFakeProjectEngine>;

/** The desktop app's bridge: `initial` as the preload read it, `set` as the main process. */
function installBridge(initial: Partial<AppSettings> = {}) {
  let saved: AppSettings = { ...APP_DEFAULTS, ...initial };
  const set = vi.fn((patch: Partial<AppSettings>) => {
    saved = { ...saved, ...patch };
    return Promise.resolve(saved);
  });
  window.appSettings = { initial: saved, set };
  /** A restart: the next start-up reads what was saved. */
  const restart = () => {
    window.appSettings = { initial: saved, set };
    reloadAppSettings();
  };
  return { set, restart, saved: () => saved };
}

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  window.localStorage.clear();
  resetErrorStore();
  resetProjectStore();
  useGridsStoreysStore.getState().clear();
  engine = installFakeProjectEngine();
  engine.addFile(JOB, { name: "Block A" });
});

afterEach(() => {
  delete window.appSettings;
  reloadAppSettings();
  uninstallFakeProjectEngine();
});

async function renderApp(project: string | null = JOB) {
  if (project) await act(() => useProjectStore.getState().openProject(project));
  return render(<AppShell />, { wrapper: AppProviders });
}

const dialog = () => screen.getByRole("dialog", { name: "Settings" });
const thisComputer = () => within(dialog()).getByRole("region", { name: "This computer" });
const thisProject = () => within(dialog()).getByRole("region", { name: "This project" });
const pick = (region: HTMLElement, label: string, value: string) =>
  fireEvent.change(within(region).getByLabelText(label), { target: { value } });

describe("opening", () => {
  it("opens from File → Settings…, Ctrl+, , the gear and the Project ribbon", async () => {
    reloadAppSettings();
    await renderApp();
    await chooseFileMenu(/Settings/);
    expect(await screen.findByRole("dialog", { name: "Settings" })).toBeInTheDocument();
    fireEvent.keyDown(dialog(), { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    fireEvent.keyDown(window, { key: ",", ctrlKey: true });
    expect(await screen.findByRole("dialog", { name: "Settings" })).toBeInTheDocument();
    fireEvent.keyDown(dialog(), { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const titleBar = document.querySelector("[data-drag-region]") as HTMLElement;
    fireEvent.click(within(titleBar).getByRole("button", { name: "Settings (Ctrl+,)" }));
    expect(await screen.findByRole("dialog", { name: "Settings" })).toBeInTheDocument();
    fireEvent.keyDown(dialog(), { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    openTab("Project");
    fireEvent.click(
      within(screen.getByRole("toolbar", { name: "Project tools" })).getByRole("button", {
        name: "Settings…",
      }),
    );
    expect(await screen.findByRole("dialog", { name: "Settings" })).toBeInTheDocument();
  });

  it("without a project only this computer's settings show", async () => {
    reloadAppSettings();
    await renderApp(null);
    fireEvent.keyDown(window, { key: ",", ctrlKey: true });
    await screen.findByRole("dialog", { name: "Settings" });
    expect(thisComputer()).toBeInTheDocument();
    expect(within(dialog()).queryByRole("region", { name: "This project" })).toBeNull();
    expect(
      within(dialog()).getByText("Open a project to change its settings."),
    ).toBeInTheDocument();
    expect(within(dialog()).getByText("Autosave is always on.")).toBeInTheDocument();
  });
});

describe("app settings (this computer)", () => {
  it("each setting is saved through the main process and comes back after a restart", async () => {
    const bridge = installBridge();
    reloadAppSettings();
    const { unmount } = await renderApp();
    fireEvent.keyDown(window, { key: ",", ctrlKey: true });
    await screen.findByRole("dialog", { name: "Settings" });
    pick(thisComputer(), "Theme", "dark");
    pick(thisComputer(), "Length unit for new projects", "m");
    pick(thisComputer(), "Design code for new projects", "EC2");
    pick(thisComputer(), "National Annex for new projects", "Recommended (CEN)");
    fireEvent.click(within(thisComputer()).getByLabelText(/Show the Start screen on launch/));
    expect(bridge.set.mock.calls.map((c) => c[0])).toEqual([
      { theme: "dark" },
      { default_length_unit: "m" },
      { default_code: "EC2" },
      { default_edition: { EC2: "Recommended (CEN)" } },
      { show_start_screen: false },
    ]);
    unmount();
    act(() => bridge.restart());
    await act(() => useProjectStore.getState().closeProject());
    resetProjectStore();
    render(<AppShell />, { wrapper: AppProviders });
    fireEvent.keyDown(window, { key: ",", ctrlKey: true });
    await screen.findByRole("dialog", { name: "Settings" });
    expect(within(thisComputer()).getByLabelText("Theme")).toHaveValue("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(within(thisComputer()).getByLabelText("Length unit for new projects")).toHaveValue("m");
    expect(within(thisComputer()).getByLabelText("Design code for new projects")).toHaveValue(
      "EC2",
    );
    expect(within(thisComputer()).getByLabelText("National Annex for new projects")).toHaveValue(
      "Recommended (CEN)",
    );
    expect(within(thisComputer()).getByLabelText(/Show the Start screen/)).not.toBeChecked();
  });

  it("outside the desktop app they are kept in localStorage", async () => {
    reloadAppSettings();
    await renderApp(null);
    fireEvent.keyDown(window, { key: ",", ctrlKey: true });
    await screen.findByRole("dialog", { name: "Settings" });
    pick(thisComputer(), "Length unit for new projects", "m");
    const saved = JSON.parse(window.localStorage.getItem(APP_SETTINGS_STORAGE_KEY) ?? "{}") as {
      default_length_unit: string;
    };
    expect(saved.default_length_unit).toBe("m");
    reloadAppSettings();
    fireEvent.keyDown(window, { key: ",", ctrlKey: true });
    await screen.findByRole("dialog", { name: "Settings" });
    expect(within(thisComputer()).getByLabelText("Length unit for new projects")).toHaveValue("m");
  });

  it("Follow Windows follows the system scheme; the title bar toggle stays in sync", async () => {
    const media = installMatchMedia(false);
    const bridge = installBridge();
    reloadAppSettings();
    await renderApp(null);
    fireEvent.keyDown(window, { key: ",", ctrlKey: true });
    await screen.findByRole("dialog", { name: "Settings" });
    pick(thisComputer(), "Theme", "system");
    expect(bridge.set).toHaveBeenLastCalledWith({ theme: "system" });
    expect(document.documentElement.dataset.theme).toBe("light");
    act(() => media.setMatches(true)); // Windows switches to dark
    expect(document.documentElement.dataset.theme).toBe("dark");
    // The quick toggle (System → Light) changes the same setting.
    fireEvent.keyDown(dialog(), { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const titleBar = document.querySelector("[data-drag-region]") as HTMLElement;
    fireEvent.click(within(titleBar).getByRole("button", { name: /^Theme: System/ }));
    expect(bridge.set).toHaveBeenLastCalledWith({ theme: "light" });
    fireEvent.keyDown(window, { key: ",", ctrlKey: true });
    await screen.findByRole("dialog", { name: "Settings" });
    expect(within(thisComputer()).getByLabelText("Theme")).toHaveValue("light");
  });

  it("a new project starts from this computer's defaults", async () => {
    installBridge({
      default_length_unit: "m",
      default_code: "EC2",
      default_edition: { EC2: "Recommended (CEN)" },
    });
    reloadAppSettings();
    await renderApp(null);
    await chooseFileMenu(/New project/);
    const setup = await screen.findByRole("region", { name: "New project" });
    expect(within(setup).getByLabelText("Design code")).toHaveValue("EC2");
    expect(within(setup).getByLabelText("National Annex")).toHaveValue("Recommended (CEN)");
    expect(within(setup).getByLabelText("Length unit (grids, storey heights)")).toHaveValue("m");
    engine.bridge.chooseNew.mockResolvedValueOnce({ chosen: true, path: NEW, overwrite: false });
    fireEvent.click(within(setup).getByRole("button", { name: "Create…" }));
    await waitFor(() => expect(engine.callsTo("/api/v1/project/create")).toHaveLength(1));
    const body = engine.callsTo("/api/v1/project/create")[0]?.body as {
      settings: { length_unit: string; code: string; ec2: { national_annex: string } };
    };
    expect(body.settings.length_unit).toBe("m");
    expect(body.settings.code).toBe("EC2");
    expect(body.settings.ec2.national_annex).toBe("Recommended (CEN)");
  });

  it("with the Start screen off, launch reopens the last project; on, the Start screen", async () => {
    engine.setRecent([
      { path: JOB, name: "Block A", opened_at: "2026-11-21T09:00:00Z", missing: false },
    ]);
    installBridge({ show_start_screen: false });
    reloadAppSettings();
    const { unmount } = render(<AppShell />, { wrapper: AppProviders });
    await waitFor(() => expect(useProjectStore.getState().opened?.path).toBe(JOB));
    unmount();
    await act(() => useProjectStore.getState().closeProject());
    resetProjectStore();
    installBridge({ show_start_screen: true });
    reloadAppSettings();
    render(<AppShell />, { wrapper: AppProviders });
    expect(await screen.findByRole("region", { name: "Start" })).toBeInTheDocument();
    expect(useProjectStore.getState().opened).toBeNull();
  });
});

describe("launch with the Start screen off: when the last project cannot be reopened", () => {
  const recentEntry = (missing: boolean) => ({
    path: JOB,
    name: "Block A",
    opened_at: "2026-11-21T09:00:00Z",
    missing,
  });
  const notice = () => screen.findByRole("status", { name: "Notice" });

  beforeEach(() => {
    installBridge({ show_start_screen: false });
    reloadAppSettings();
  });

  it("missing or moved: the Start screen with a notice, nothing opened", async () => {
    engine.setRecent([recentEntry(true)]);
    render(<AppShell />, { wrapper: AppProviders });
    expect(await notice()).toHaveTextContent(
      "Could not reopen the last project: job.mtsd was not found (moved or deleted). The Start screen is shown.",
    );
    expect(screen.getByRole("region", { name: "Start" })).toBeInTheDocument();
    expect(engine.callsTo("/api/v1/project/open")).toEqual([]);
  });

  it("open in another window: the Start screen with a notice, no open attempted", async () => {
    engine.setRecent([recentEntry(false)]);
    engine.recovery.set(JOB, { lock: "in_use", backups: [] });
    render(<AppShell />, { wrapper: AppProviders });
    expect(await notice()).toHaveTextContent(
      "Could not reopen the last project: job.mtsd is open in another window. The Start screen is shown.",
    );
    expect(screen.getByRole("region", { name: "Start" })).toBeInTheDocument();
    expect(engine.callsTo("/api/v1/project/open")).toEqual([]);
  });

  it("refused by the engine (e.g. moved since the list was read): notice and the reason", async () => {
    engine.files.delete(JOB); // the list still shows it, the engine cannot find it
    engine.setRecent([recentEntry(false)]);
    render(<AppShell />, { wrapper: AppProviders });
    expect(await notice()).toHaveTextContent(
      "Could not reopen the last project: job.mtsd could not be opened (the reason is in the Errors panel). The Start screen is shown.",
    );
    expect(screen.getByRole("region", { name: "Start" })).toBeInTheDocument();
    expect(useErrorStore.getState().errors.map((e) => e.message)).toContain(`${JOB} was not found`);
  });

  it("left by a crash: it reopens, with the engine's recovery path", async () => {
    engine.setRecent([recentEntry(false)]);
    engine.recovery.set(JOB, { lock: "crashed", backups: [] });
    render(<AppShell />, { wrapper: AppProviders });
    await waitFor(() => expect(useProjectStore.getState().opened?.path).toBe(JOB));
  });
});

describe("project settings (through the engine)", () => {
  it("length unit and code go to /project/settings and survive save → close → open", async () => {
    reloadAppSettings();
    await renderApp();
    fireEvent.keyDown(window, { key: ",", ctrlKey: true });
    await screen.findByRole("dialog", { name: "Settings" });
    pick(thisProject(), "Length unit (grids, storey heights)", "m");
    await waitFor(() => expect(engine.settingsBodies().at(-1)?.length_unit).toBe("m"));
    // A code change asks first (all results out of date).
    pick(thisProject(), "Design code", "EC2");
    expect(await screen.findByRole("dialog", { name: "Change design code?" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Change code" }));
    await waitFor(() => expect(engine.settingsBodies().at(-1)?.code).toBe("EC2"));
    pick(thisProject(), "National Annex", "Recommended (CEN)");
    await waitFor(() =>
      expect(engine.settingsBodies().at(-1)?.ec2.national_annex).toBe("Recommended (CEN)"),
    );
    await act(() => useProjectStore.getState().closeProject());
    await act(() => useProjectStore.getState().openProject(JOB));
    const settings = useProjectStore.getState().opened?.project.settings;
    expect([settings?.length_unit, settings?.code, settings?.ec2.national_annex]).toEqual([
      "m",
      "EC2",
      "Recommended (CEN)",
    ]);
  });
});
