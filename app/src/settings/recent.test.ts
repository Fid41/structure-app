import path from "node:path";
import { describe, expect, it } from "vitest";
import { createRecentStore, RECENT_LIMIT, type RecentDeps } from "./recent.js";

const SETTINGS = path.resolve("userData", "app-settings.json");
const job = (n: number | string) => path.resolve("jobs", `job${n}.mtsd`);

function fakeFs(initial?: string, missing: string[] = [], caseInsensitive = false) {
  const files = new Map<string, string>();
  if (initial !== undefined) files.set(SETTINGS, initial);
  let tick = 0;
  const deps: RecentDeps = {
    readFile: (p) => {
      const data = files.get(p);
      return data === undefined
        ? Promise.reject(Object.assign(new Error("ENOENT"), { code: "ENOENT" }))
        : Promise.resolve(data);
    },
    writeFile: (p, data) => {
      files.set(p, data);
      return Promise.resolve();
    },
    rename: (from, to) => {
      const data = files.get(from);
      if (data === undefined)
        return Promise.reject(Object.assign(new Error("ENOENT"), { code: "ENOENT" }));
      files.delete(from);
      files.set(to, data);
      return Promise.resolve();
    },
    exists: (p) => Promise.resolve(!missing.includes(p)),
    settingsPath: SETTINGS,
    now: () => new Date(Date.UTC(2026, 10, 16, 12, 0, tick++)),
    caseInsensitive,
  };
  const saved = () => JSON.parse(files.get(SETTINGS) ?? "null") as Record<string, unknown>;
  return { deps, files, saved };
}

describe("recent projects", () => {
  it("starts empty when there is no settings file", async () => {
    await expect(createRecentStore(fakeFs().deps).list()).resolves.toEqual([]);
  });

  it("adds newest first with name and time", async () => {
    const fs = fakeFs();
    const store = createRecentStore(fs.deps);
    await store.add(job(1), "Block A");
    const list = await store.add(job(2), "  Block B  ");
    expect(list).toEqual([
      { path: job(2), name: "Block B", opened_at: "2026-11-16T12:00:01.000Z", missing: false },
      { path: job(1), name: "Block A", opened_at: "2026-11-16T12:00:00.000Z", missing: false },
    ]);
    expect(await store.list()).toEqual(list);
    expect([...fs.files.keys()]).toEqual([SETTINGS]); // temp file renamed over it
  });

  it("re-opening moves a project to the top without a duplicate", async () => {
    const store = createRecentStore(fakeFs().deps);
    await store.add(job(1), "A");
    await store.add(job(2), "B");
    const list = await store.add(job(1), "A renamed");
    expect(list.map((e) => [e.path, e.name])).toEqual([
      [job(1), "A renamed"],
      [job(2), "B"],
    ]);
  });

  it("treats paths differing only in case as one on Windows", async () => {
    const store = createRecentStore(fakeFs(undefined, [], true).deps);
    await store.add(job("A"), "A");
    const list = await store.add(job("a"), "A again");
    expect(list).toHaveLength(1);
    expect(list[0]?.path).toBe(job("a"));
  });

  it(`keeps at most ${RECENT_LIMIT}`, async () => {
    const store = createRecentStore(fakeFs().deps);
    for (let n = 1; n <= 12; n++) await store.add(job(n), `Job ${n}`);
    const list = await store.list();
    expect(list).toHaveLength(RECENT_LIMIT);
    expect(list[0]?.path).toBe(job(12));
    expect(list.at(-1)?.path).toBe(job(3));
  });

  it("flags missing files instead of dropping them", async () => {
    const store = createRecentStore(fakeFs(undefined, [job(1)]).deps);
    await store.add(job(1), "Gone");
    const list = await store.add(job(2), "Here");
    expect(list.map((e) => e.missing)).toEqual([false, true]);
  });

  it("removes an entry", async () => {
    const store = createRecentStore(fakeFs().deps);
    await store.add(job(1), "A");
    await store.add(job(2), "B");
    await expect(store.remove(job(2))).resolves.toMatchObject([{ path: job(1) }]);
  });

  it("keeps other app settings in the file", async () => {
    const fs = fakeFs(JSON.stringify({ theme: "dark", recent: [] }));
    await createRecentStore(fs.deps).add(job(1), "A");
    expect(fs.saved()["theme"]).toBe("dark");
  });

  it.each([
    ["corrupt JSON", "{ not json"],
    ["an array", "[1, 2]"],
    ["recent not a list", JSON.stringify({ recent: "x" })],
  ])("falls back to an empty list for %s", async (_label, content) => {
    const fs = fakeFs(content);
    const store = createRecentStore(fs.deps);
    await expect(store.list()).resolves.toEqual([]);
    await store.add(job(1), "A");
    expect(await store.list()).toHaveLength(1);
  });

  it("drops malformed entries from the file", async () => {
    const good = { path: job(1), name: "A", opened_at: "2026-11-16T12:00:00.000Z" };
    const content = JSON.stringify({
      recent: [good, { path: "relative.mtsd", name: "x", opened_at: "t" }, { path: job(2) }, 7],
    });
    await expect(createRecentStore(fakeFs(content).deps).list()).resolves.toEqual([
      { ...good, missing: false },
    ]);
  });

  it("refuses paths that are not absolute .mtsd files and names that are not text", async () => {
    const store = createRecentStore(fakeFs().deps);
    await expect(store.add("job.mtsd", "A")).rejects.toThrow("Not a project file path");
    await expect(store.add(path.resolve("job.exe"), "A")).rejects.toThrow();
    await expect(store.add(job(1), 5)).rejects.toThrow("Project name must be text");
    await expect(store.remove(5)).rejects.toThrow();
  });

  it("cuts long names to the engine limit", async () => {
    const list = await createRecentStore(fakeFs().deps).add(job(1), "x".repeat(300));
    expect(list[0]?.name).toHaveLength(200);
  });

  it("runs updates one at a time so none is lost", async () => {
    const store = createRecentStore(fakeFs().deps);
    await Promise.all([1, 2, 3, 4, 5].map((n) => store.add(job(n), `J${n}`)));
    expect((await store.list()).map((e) => e.name)).toEqual(["J5", "J4", "J3", "J2", "J1"]);
  });

  it("a failed update does not block later ones", async () => {
    const store = createRecentStore(fakeFs().deps);
    await expect(store.add("bad", "x")).rejects.toThrow();
    await expect(store.add(job(1), "A")).resolves.toHaveLength(1);
  });
});
