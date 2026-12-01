import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { AppProviders } from "./test/AppProviders";

afterEach(() => {
  vi.unstubAllEnvs();
  window.location.hash = "";
});

function goToHash(hash: string): void {
  act(() => {
    window.location.hash = hash;
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
}

describe("App", () => {
  it("renders the shell: top bar, sidebar, Start screen (no project open) and status bar", () => {
    render(<App />, { wrapper: AppProviders });
    expect(screen.getByRole("heading", { name: "No project open" })).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Sidebar" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Start" })).toBeInTheDocument();
    expect(screen.getByRole("contentinfo")).toHaveTextContent("out of date");
  });

  it("no longer shows the temporary Components link", () => {
    render(<App />, { wrapper: AppProviders });
    expect(screen.queryByRole("link", { name: "Components" })).not.toBeInTheDocument();
  });

  it("opens the dev components page from its hash in dev builds", async () => {
    render(<App />, { wrapper: AppProviders });
    goToHash("#/dev/components");
    expect(await screen.findByTestId("showcase-light")).toBeInTheDocument();
  });
});

describe("dev pages in a production build (import.meta.env.DEV false)", () => {
  it("routes none of the dev pages (#/dev/components, canvas-perf, view3d-perf): the shell shows", async () => {
    vi.stubEnv("DEV", false);
    vi.stubEnv("PROD", true);
    vi.resetModules();
    const { App: ProductionApp } = await import("./App");
    const { AppProviders: Providers } = await import("./test/AppProviders");
    for (const hash of ["#/dev/canvas-perf", "#/dev/components", "#/dev/view3d-perf"]) {
      const { unmount } = render(<ProductionApp />, { wrapper: Providers });
      goToHash(hash);
      expect(screen.getByRole("region", { name: "Start" })).toBeInTheDocument();
      expect(screen.queryByText("Canvas performance")).toBeNull();
      expect(screen.queryByTestId("showcase-light")).toBeNull();
      unmount();
    }
  });
});
