import path from "node:path";
import { describe, expect, it, vi } from "vitest";
import {
  chooseNewProjectPath,
  chooseProjectToOpen,
  isProjectPath,
  projectFileName,
  type ProjectDialogDeps,
} from "./projectDialogs.js";

const DOCS = path.resolve("Documents");
const JOB = path.resolve("jobs", "job.mtsd");

function deps(
  open: { canceled: boolean; filePaths: string[] } = { canceled: true, filePaths: [] },
  save: { canceled: boolean; filePath?: string } = { canceled: true },
  existing: string[] = [],
) {
  return {
    showOpenDialog: vi.fn(() => Promise.resolve(open)),
    showSaveDialog: vi.fn(() => Promise.resolve(save)),
    exists: vi.fn((p: string) => Promise.resolve(existing.includes(p))),
    defaultDir: DOCS,
  } satisfies ProjectDialogDeps;
}

describe("chooseProjectToOpen", () => {
  it("opens the dialog filtered to .mtsd files in the default folder", async () => {
    const d = deps({ canceled: false, filePaths: [JOB] });
    await expect(chooseProjectToOpen(d, "open")).resolves.toEqual({ chosen: true, path: JOB });
    expect(d.showOpenDialog).toHaveBeenCalledWith({
      title: "Open project",
      defaultPath: DOCS,
      filters: [{ name: "Project", extensions: ["mtsd"] }],
      properties: ["openFile"],
    });
  });

  it("uses the recover title for recovery and open for anything else", async () => {
    const d = deps();
    await chooseProjectToOpen(d, "recover");
    await chooseProjectToOpen(d, "delete everything");
    const titles = d.showOpenDialog.mock.calls.map((call) => (call as unknown[])[0]);
    expect(titles).toMatchObject([
      { title: "Recover project from a snapshot" },
      { title: "Open project" },
    ]);
  });

  it("returns not chosen on cancel", async () => {
    await expect(chooseProjectToOpen(deps(), "open")).resolves.toEqual({ chosen: false });
  });

  it("refuses a file that is not a project", async () => {
    const d = deps({ canceled: false, filePaths: [path.resolve("notes.txt")] });
    await expect(chooseProjectToOpen(d, "open")).rejects.toThrow("Choose a project file (.mtsd)");
  });
});

describe("chooseNewProjectPath", () => {
  it("suggests the project name as the file name", async () => {
    const d = deps();
    await chooseNewProjectPath(d, "Block A: phase 1");
    expect(d.showSaveDialog).toHaveBeenCalledWith({
      title: "Create project",
      defaultPath: path.join(DOCS, "Block A- phase 1.mtsd"),
      filters: [{ name: "Project", extensions: ["mtsd"] }],
    });
  });

  it("titles the dialog for Save As (unit 3.5g-1)", async () => {
    const d = deps(undefined, { canceled: false, filePath: JOB }, [JOB]);
    await expect(chooseNewProjectPath(d, "Block A", "save-as")).resolves.toEqual({
      chosen: true,
      path: JOB,
      overwrite: true,
    });
    expect(d.showSaveDialog).toHaveBeenCalledWith(
      expect.objectContaining({ title: "Save project as" }),
    );
  });

  it("returns the path without overwrite for a new file", async () => {
    const d = deps(undefined, { canceled: false, filePath: JOB });
    await expect(chooseNewProjectPath(d, "x")).resolves.toEqual({
      chosen: true,
      path: JOB,
      overwrite: false,
    });
  });

  it("sets overwrite when the dialog confirmed replacing an existing file", async () => {
    const d = deps(undefined, { canceled: false, filePath: JOB }, [JOB]);
    await expect(chooseNewProjectPath(d, "x")).resolves.toMatchObject({ overwrite: true });
  });

  it("adds .mtsd and never overwrites the file the user did not confirm", async () => {
    const typed = path.resolve("jobs", "job");
    const d = deps(undefined, { canceled: false, filePath: typed }, [JOB]);
    await expect(chooseNewProjectPath(d, "x")).resolves.toEqual({
      chosen: true,
      path: JOB,
      overwrite: false,
    });
  });

  it("returns not chosen on cancel", async () => {
    await expect(chooseNewProjectPath(deps(), "x")).resolves.toEqual({ chosen: false });
  });
});

describe("names and paths", () => {
  it("cleans the suggested file name", () => {
    expect(projectFileName("Block/A?")).toBe("Block-A-.mtsd");
    expect(projectFileName("  ..  ")).toBe("project.mtsd");
    expect(projectFileName(42)).toBe("project.mtsd");
    expect(projectFileName("job.MTSD")).toBe("job.MTSD");
  });

  it("accepts only absolute .mtsd paths", () => {
    expect(isProjectPath(JOB)).toBe(true);
    expect(isProjectPath(path.resolve("JOB.MTSD"))).toBe(true);
    expect(isProjectPath("job.mtsd")).toBe(false);
    expect(isProjectPath(path.resolve("job.sqlite"))).toBe(false);
    expect(isProjectPath(7)).toBe(false);
  });
});
