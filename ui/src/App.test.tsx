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
    expect(screen.getByRole("contentinfo")).toHaveTextContent("Out of date");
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
