import { afterEach, describe, expect, it, vi } from "vitest";
import {
  addRecentProject,
  chooseNewProjectPath,
  chooseProjectToOpen,
  listRecentProjects,
  removeRecentProject,
  type ProjectFilesBridge,
} from "./bridge";

function install(): ProjectFilesBridge {
  const fake: ProjectFilesBridge = {
    chooseToOpen: vi.fn(() => Promise.resolve({ chosen: true as const, path: "C:\\j\\a.mtsd" })),
    chooseNew: vi.fn(() =>
      Promise.resolve({ chosen: true as const, path: "C:\\j\\b.mtsd", overwrite: false }),
    ),
    recent: {
      list: vi.fn(() => Promise.resolve([])),
      add: vi.fn(() => Promise.resolve([])),
      remove: vi.fn(() => Promise.resolve([])),
    },
  };
  window.projectFiles = fake;
  return fake;
}

afterEach(() => {
  delete window.projectFiles;
});

describe("project files bridge", () => {
  it("passes calls to the preload", async () => {
    const fake = install();
    await expect(chooseProjectToOpen()).resolves.toEqual({ chosen: true, path: "C:\\j\\a.mtsd" });
    await chooseProjectToOpen("recover");
    expect(fake.chooseToOpen).toHaveBeenLastCalledWith("recover");
    await chooseNewProjectPath("Block A");
    expect(fake.chooseNew).toHaveBeenCalledWith("Block A");
    await addRecentProject("C:\\j\\a.mtsd", "A");
    expect(fake.recent.add).toHaveBeenCalledWith("C:\\j\\a.mtsd", "A");
    await removeRecentProject("C:\\j\\a.mtsd");
    expect(fake.recent.remove).toHaveBeenCalledWith("C:\\j\\a.mtsd");
  });

  it("outside the desktop app: dialogs reject, the recent list is empty", async () => {
    await expect(chooseProjectToOpen()).rejects.toThrow("Project files need the desktop app");
    await expect(chooseNewProjectPath("x")).rejects.toThrow("Project files need the desktop app");
    await expect(addRecentProject("p", "n")).rejects.toThrow("Project files need the desktop app");
    await expect(listRecentProjects()).resolves.toEqual([]);
  });
});
