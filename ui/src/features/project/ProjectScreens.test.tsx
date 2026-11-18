import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { AppProviders } from "../../test/AppProviders";
import { installFakeProjectEngine, uninstallFakeProjectEngine } from "../../test/fakeProjectEngine";
import { resetErrorStore, useErrorStore } from "../errors/errorStore";
import { resetQuickBeamStore } from "../quick-beam/quickBeamStore";
import { AppShell } from "../shell/AppShell";
import { LAYOUT_DEFAULTS, useLayoutStore } from "../shell/layoutStore";
import { resetProjectStore } from "./projectStore";
import { defaultSettings, type ProjectSettings } from "./settingsSchema";

const JOB = "C:\\jobs\\job.mtsd";
const OTHER = "C:\\jobs\\other.mtsd";
const GONE = "C:\\jobs\\gone.mtsd";

let engine: ReturnType<typeof installFakeProjectEngine>;

beforeEach(() => {
  useLayoutStore.setState(LAYOUT_DEFAULTS);
  resetQuickBeamStore();
  resetErrorStore();
  resetProjectStore();
  engine = installFakeProjectEngine();
});

afterEach(() => {
  uninstallFakeProjectEngine();
});

function renderApp(): void {
  render(<AppShell />, { wrapper: AppProviders });
}

function start(): HTMLElement {
  return screen.getByRole("region", { name: "Start" });
}

function field(label: string): HTMLElement {
  return screen.getByLabelText(label);
}

/** Type text the way a user does: one change per keystroke. */
function typeKeys(label: string, text: string): void {
  const input = field(label);
  fireEvent.focus(input);
  for (let i = 1; i <= text.length; i++) {
    fireEvent.change(input, { target: { value: text.slice(0, i) } });
  }
}

async function openFromRecent(name: string): Promise<void> {
  const row = await within(start()).findByRole("listitem", { name });
  fireEvent.click(within(row).getByRole("button", { name: /^Open/ }));
  await waitFor(() => expect(screen.queryByRole("region", { name: "Start" })).toBeNull());
}

async function openSetup(): Promise<HTMLElement> {
  fireEvent.click(
    within(screen.getByRole("navigation", { name: "Sidebar" })).getByRole("button", {
      name: "Project",
    }),
  );
  return screen.findByRole("region", { name: "Project setup" });
}

async function settled(): Promise<void> {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

describe("Start screen", () => {
  it("shows New, Open, Recover and the recent list with its flags", async () => {
    engine.addFile(JOB, { name: "Block A" });
    engine.addFile(OTHER, { name: "Block B" });
    engine.setRecent([
      { path: JOB, name: "Block A", opened_at: "2026-11-16T09:00:00Z", missing: false },
      { path: OTHER, name: "Block B", opened_at: "2026-11-15T09:00:00Z", missing: false },
      { path: GONE, name: "Old job", opened_at: "2026-11-01T09:00:00Z", missing: true },
    ]);
    engine.recovery.set(JOB, { lock: "crashed", backups: [] });
    engine.recovery.set(OTHER, { lock: "in_use", backups: [] });
    renderApp();
    for (const name of ["New project", "Open…", "Recover…"]) {
      expect(within(start()).getByRole("button", { name })).toBeEnabled();
    }
    expect(screen.getByRole("heading", { name: "No project open" })).toBeInTheDocument();

    const crashed = await within(start()).findByRole("listitem", { name: "Block A" });
    await within(crashed).findByText("Did not close cleanly", { exact: false });
    expect(within(crashed).getByRole("button", { name: "Open latest autosave" })).toBeEnabled();
    expect(within(crashed).getByRole("button", { name: "Recover snapshot…" })).toBeEnabled();
    expect(within(crashed).getByText(JOB)).toBeInTheDocument();

    const inUse = within(start()).getByRole("listitem", { name: "Block B" });
    expect(await within(inUse).findByText("– Open in another window")).toBeInTheDocument();
    expect(within(inUse).getByRole("button", { name: "Open" })).toBeDisabled();

    const gone = within(start()).getByRole("listitem", { name: "Old job" });
    expect(within(gone).getByText("✗ File not found")).toBeInTheDocument();
    expect(within(gone).queryByRole("button", { name: "Open" })).toBeNull();
    // No recovery request for a missing file.
    expect(engine.callsTo("/api/v1/project/recovery").map((c) => c.path)).toHaveLength(2);
  });

  it("removes a recent entry", async () => {
    engine.setRecent([{ path: GONE, name: "Old job", opened_at: "x", missing: true }]);
    renderApp();
    const row = await within(start()).findByRole("listitem", { name: "Old job" });
    fireEvent.click(within(row).getByRole("button", { name: "Remove Old job from the list" }));
    await waitFor(() => expect(within(start()).getByText("No recent projects.")).toBeVisible());
    expect(engine.bridge.recent.remove).toHaveBeenCalledWith(GONE);
  });

  it("opens a project chosen in the native Open dialog", async () => {
    engine.addFile(JOB, { name: "Block A" });
    engine.bridge.chooseToOpen.mockResolvedValue({ chosen: true, path: JOB });
    renderApp();
    fireEvent.click(within(start()).getByRole("button", { name: "Open…" }));
    await screen.findByRole("region", { name: "Canvas" });
    expect(engine.bridge.chooseToOpen).toHaveBeenCalledWith("open");
    expect(engine.callsTo("/api/v1/project/open")[0]?.body).toEqual({ path: JOB });
    expect(screen.getByRole("heading", { name: "Block A" })).toBeInTheDocument();
    expect(screen.getByText("BS 8110 Amd 3")).toBeInTheDocument();
    expect(engine.bridge.recent.add).toHaveBeenCalledWith(JOB, "Block A");
  });

  it("a cancelled Open dialog sends nothing", async () => {
    renderApp();
    fireEvent.click(within(start()).getByRole("button", { name: "Open…" }));
    await settled();
    expect(engine.callsTo("/api/v1/project/open")).toHaveLength(0);
    expect(start()).toBeInTheDocument();
  });

  it("an engine refusal goes to the Errors panel, not a pop-up", async () => {
    engine.setRecent([{ path: GONE, name: "Moved job", opened_at: "x", missing: false }]);
    renderApp();
    const row = await within(start()).findByRole("listitem", { name: "Moved job" });
    fireEvent.click(within(row).getByRole("button", { name: "Open" }));
    await waitFor(() => expect(useErrorStore.getState().errors).toHaveLength(1));
    expect(useErrorStore.getState().errors[0]).toMatchObject({
      source: "Project",
      message: `${GONE} was not found`,
    });
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(start()).toBeInTheDocument();
  });

  it("recovers a crashed project from a chosen snapshot and shows the notice", async () => {
    engine.addFile(JOB, { name: "Block A" });
    engine.setRecent([{ path: JOB, name: "Block A", opened_at: "x", missing: false }]);
    engine.recovery.set(JOB, {
      lock: "crashed",
      backups: [
        { name: "job-20261116T120400000000Z.mtsd", saved_at: "2026-11-16T12:04:00Z" },
        { name: "job-20261116T115900000000Z.mtsd", saved_at: "2026-11-16T11:59:00Z" },
      ],
    });
    renderApp();
    const row = await within(start()).findByRole("listitem", { name: "Block A" });
    fireEvent.click(await within(row).findByRole("button", { name: "Recover snapshot…" }));
    const dialog = screen.getByRole("dialog", { name: "Recover job.mtsd" });
    const radios = within(dialog).getAllByRole("radio");
    expect(radios).toHaveLength(2);
    expect(radios[0]).toBeChecked(); // newest first, chosen by default
    expect(within(dialog).getByText("newest")).toBeInTheDocument();
    fireEvent.click(radios[1] as HTMLElement);
    fireEvent.click(within(dialog).getByRole("button", { name: "Recover" }));
    await screen.findByRole("region", { name: "Canvas" });
    expect(engine.callsTo("/api/v1/project/recover")[0]?.body).toEqual({
      path: JOB,
      backup: "job-20261116T115900000000Z.mtsd",
    });
    const notice = screen.getByRole("status", { name: "Notice" });
    expect(notice).toHaveTextContent("Recovered the snapshot job-20261116T115900000000Z.mtsd.");
    fireEvent.click(within(notice).getByRole("button", { name: "Dismiss notice" }));
    expect(screen.queryByText(/Recovered the snapshot/)).toBeNull();
  });

  it("Recover… asks for a file and lists its snapshots, or says there are none", async () => {
    engine.bridge.chooseToOpen.mockResolvedValue({ chosen: true, path: OTHER });
    renderApp();
    fireEvent.click(within(start()).getByRole("button", { name: "Recover…" }));
    const dialog = await screen.findByRole("dialog", { name: "Recover other.mtsd" });
    expect(engine.bridge.chooseToOpen).toHaveBeenCalledWith("recover");
    expect(within(dialog).getByText("No snapshots found for other.mtsd.")).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Recover" })).toBeDisabled();
  });
});

describe("New project", () => {
  it("starts from the engine's practice defaults and creates with the chosen settings", async () => {
    engine.bridge.chooseNew.mockResolvedValue({ chosen: true, path: JOB, overwrite: true });
    renderApp();
    fireEvent.click(within(start()).getByRole("button", { name: "New project" }));
    const form = screen.getByRole("region", { name: "New project" });
    expect(within(form).getByLabelText("Concrete fcu")).toHaveValue("30");
    expect(within(form).getByLabelText("Beams")).toHaveValue("30");
    expect(within(form).getByLabelText("Design code")).toHaveValue("BS8110");

    typeKeys("Name", "Block A");
    fireEvent.blur(field("Name"));
    // Switching the code of a new project needs no warning (no results yet).
    fireEvent.change(field("Design code"), { target: { value: "EC2" } });
    expect(screen.queryByRole("dialog")).toBeNull();
    typeKeys("Concrete fck", "35");
    fireEvent.blur(field("Concrete fck"));
    fireEvent.change(field("Bar mark"), { target: { value: "H" } });
    fireEvent.click(within(form).getByRole("button", { name: "Create…" }));

    await screen.findByRole("region", { name: "Project setup" });
    expect(engine.bridge.chooseNew).toHaveBeenCalledWith("Block A");
    const defaults = defaultSettings();
    const expected: ProjectSettings = {
      ...defaults,
      name: "Block A",
      code: "EC2",
      ec2: { ...defaults.ec2, fck_MPa: 35 },
      bar_mark: "H",
    };
    expect(engine.callsTo("/api/v1/project/create")[0]?.body).toEqual({
      path: JOB,
      settings: expected,
      overwrite: true,
    });
    expect(screen.getByRole("heading", { name: "Block A" })).toBeInTheDocument();
    expect(screen.getByText("EC2 UK NA")).toBeInTheDocument();
    expect(engine.bridge.recent.add).toHaveBeenCalledWith(JOB, "Block A");
  });

  it("blocks Create… while a number is out of the engine's range", () => {
    renderApp();
    fireEvent.click(within(start()).getByRole("button", { name: "New project" }));
    const form = screen.getByRole("region", { name: "New project" });
    typeKeys("Concrete fcu", "60");
    expect(within(form).getByText("✗ Must be at most 50 N/mm²")).toBeInTheDocument();
    expect(within(form).getByRole("button", { name: "Create…" })).toBeDisabled();
    fireEvent.change(field("Concrete fcu"), { target: { value: "40" } });
    expect(within(form).getByRole("button", { name: "Create…" })).toBeEnabled();
  });

  it("limits and choices come from the engine schema", () => {
    renderApp();
    fireEvent.click(within(start()).getByRole("button", { name: "New project" }));
    for (const label of ["Main steel fy", "Link steel fyv"]) {
      const names = within(field(label))
        .getAllByRole("option")
        .map((o) => o.textContent);
      expect(names).toEqual(["250 (mild)", "460 (high yield)"]);
    }
    typeKeys("Beams", "10");
    expect(screen.getByText("✗ Must be at least 15 mm")).toBeInTheDocument();
    fireEvent.change(field("Design code"), { target: { value: "EC2" } });
    typeKeys("Main steel fyk", "650");
    expect(screen.getByText("✗ Must be at most 600 N/mm²")).toBeInTheDocument();
    typeKeys("Cover deviation Δcdev", "20");
    expect(screen.getByText("✗ Must be at most 15 mm")).toBeInTheDocument();
    expect(screen.queryByLabelText("Main steel fy")).toBeNull(); // BS fields hidden under EC2
  });

  it("a cancelled Save dialog creates nothing and keeps the form", async () => {
    renderApp();
    fireEvent.click(within(start()).getByRole("button", { name: "New project" }));
    fireEvent.click(screen.getByRole("button", { name: "Create…" }));
    await settled();
    expect(engine.callsTo("/api/v1/project/create")).toHaveLength(0);
    expect(screen.getByRole("region", { name: "New project" })).toBeInTheDocument();
  });
});

describe("Project setup (open project)", () => {
  beforeEach(() => {
    engine.addFile(JOB, { name: "Block A" });
    engine.setRecent([{ path: JOB, name: "Block A", opened_at: "x", missing: false }]);
  });

  it("typing 35 sends one request with 35 on blur, not 3 then 35", async () => {
    renderApp();
    await openFromRecent("Block A");
    await openSetup();
    typeKeys("Concrete fcu", "35");
    expect(engine.settingsBodies()).toHaveLength(0); // nothing per keystroke
    fireEvent.blur(field("Concrete fcu"));
    await waitFor(() => expect(engine.settingsBodies()).toHaveLength(1));
    expect(engine.settingsBodies()[0]?.bs8110.fcu_MPa).toBe(35);
    // Leaving the field again without a change sends nothing more.
    fireEvent.blur(field("Concrete fcu"));
    await settled();
    expect(engine.settingsBodies()).toHaveLength(1);
  });

  it("default sizes for new elements are shown and committed on blur", async () => {
    renderApp();
    await openFromRecent("Block A");
    await openSetup();
    // The engine's practice defaults (founder): column 230 × 230, beam 230 × 450.
    expect(field("Column b")).toHaveValue("230");
    expect(field("Beam h")).toHaveValue("450");
    expect(field("Slab thickness")).toHaveValue("150");
    expect(field("Wall thickness")).toHaveValue("200");
    typeKeys("Column b", "300");
    expect(engine.settingsBodies()).toHaveLength(0);
    fireEvent.blur(field("Column b"));
    await waitFor(() => expect(engine.settingsBodies()).toHaveLength(1));
    expect(engine.settingsBodies()[0]?.default_sizes).toEqual({
      column_b_mm: 300,
      column_h_mm: 230,
      beam_b_mm: 230,
      beam_h_mm: 450,
      slab_thickness_mm: 150,
      wall_thickness_mm: 200,
    });
  });

  it("Enter commits a text field once with the whole text", async () => {
    renderApp();
    await openFromRecent("Block A");
    await openSetup();
    typeKeys("Engineer", "A. Engineer");
    expect(engine.settingsBodies()).toHaveLength(0);
    fireEvent.keyDown(field("Engineer"), { key: "Enter" });
    await waitFor(() => expect(engine.settingsBodies()).toHaveLength(1));
    expect(engine.settingsBodies()[0]?.engineer).toBe("A. Engineer");
  });

  it("an out-of-range number is never sent", async () => {
    renderApp();
    await openFromRecent("Block A");
    await openSetup();
    typeKeys("Concrete fcu", "60");
    fireEvent.blur(field("Concrete fcu"));
    await settled();
    expect(engine.settingsBodies()).toHaveLength(0);
  });

  it("changing the design code shows the warning; Cancel sends nothing", async () => {
    renderApp();
    await openFromRecent("Block A");
    await openSetup();
    fireEvent.change(field("Design code"), { target: { value: "EC2" } });
    const dialog = screen.getByRole("dialog", { name: "Change design code?" });
    expect(dialog).toHaveTextContent(
      "Change the design code from BS 8110 to EC2 (EN 1992-1-1)? All results will be marked out of date.",
    );
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    await settled();
    expect(engine.settingsBodies()).toHaveLength(0);
    expect(field("Design code")).toHaveValue("BS8110");
  });

  it("confirming the code change sends it and reports the results marked out of date", async () => {
    renderApp();
    await openFromRecent("Block A");
    await openSetup();
    fireEvent.change(field("Design code"), { target: { value: "EC2" } });
    fireEvent.click(screen.getByRole("button", { name: "Change code" }));
    await waitFor(() => expect(engine.settingsBodies()).toHaveLength(1));
    expect(engine.settingsBodies()[0]?.code).toBe("EC2");
    expect(await screen.findByText("2 results marked out of date")).toBeInTheDocument();
    expect(field("Design code")).toHaveValue("EC2");
    expect(screen.getByText("EC2 UK NA")).toBeInTheDocument(); // top bar badge from the engine
    expect(field("Concrete fck")).toBeInTheDocument();
  });

  it("an engine refusal shows the saved value again and goes to the Errors panel", async () => {
    renderApp();
    await openFromRecent("Block A");
    await openSetup();
    engine.state.refuseSettings = "settings.covers.beam_mm: cover must be 15 to 100 mm";
    typeKeys("Beams", "35");
    fireEvent.blur(field("Beams"));
    await waitFor(() => expect(field("Beams")).toHaveValue("30"));
    expect(useErrorStore.getState().errors[0]).toMatchObject({
      source: "Project",
      message: "settings.covers.beam_mm: cover must be 15 to 100 mm",
    });
  });

  it("settings survive save → close → open", async () => {
    renderApp();
    await openFromRecent("Block A");
    await openSetup();
    typeKeys("Client", "Client Ltd");
    fireEvent.blur(field("Client"));
    typeKeys("Columns", "45");
    fireEvent.blur(field("Columns"));
    fireEvent.change(field("Exposure"), { target: { value: "severe" } });
    fireEvent.change(field("Link steel fyv"), { target: { value: "250" } });
    await waitFor(() => expect(engine.settingsBodies()).toHaveLength(4));

    fireEvent.click(screen.getByRole("button", { name: "Close project" }));
    await screen.findByRole("region", { name: "Start" });
    expect(engine.callsTo("/api/v1/project/close")).toHaveLength(1);
    await openFromRecent("Block A");
    await openSetup();
    expect(field("Client")).toHaveValue("Client Ltd");
    expect(field("Columns")).toHaveValue("45");
    expect(field("Exposure")).toHaveValue("severe");
    expect(field("Link steel fyv")).toHaveValue("250");
    expect(engine.files.get(JOB)).toMatchObject({
      client: "Client Ltd",
      covers: { column_mm: 45 },
      bs8110: { exposure: "severe", fyv_MPa: 250 },
    });
  });

  it("renaming the project updates the recent list and the top bar", async () => {
    renderApp();
    await openFromRecent("Block A");
    await openSetup();
    typeKeys("Name", "Block A2");
    fireEvent.blur(field("Name"));
    await screen.findByRole("heading", { name: "Block A2" });
    expect(engine.bridge.recent.add).toHaveBeenLastCalledWith(JOB, "Block A2");
  });

  it("shows the open project again after a reload", async () => {
    engine.bridge.chooseToOpen.mockResolvedValue({ chosen: true, path: JOB });
    renderApp();
    fireEvent.click(within(start()).getByRole("button", { name: "Open…" }));
    await screen.findByRole("region", { name: "Canvas" });
    resetProjectStore();
    useLayoutStore.setState(LAYOUT_DEFAULTS);
    renderApp(); // a fresh shell asks the engine for the open project
    expect(await screen.findAllByRole("heading", { name: "Block A" })).not.toHaveLength(0);
  });
});
