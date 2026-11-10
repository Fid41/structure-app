import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { AppProviders } from "./test/AppProviders";

afterEach(() => {
  vi.unstubAllEnvs();
  window.location.hash = "";
});

describe("App", () => {
  it("renders the placeholder line", () => {
    render(<App />);
    expect(screen.getByText("Structure App")).toBeInTheDocument();
  });

  it("shows a Components link in dev builds that opens the dev page", async () => {
    render(<App />, { wrapper: AppProviders });

    const link = screen.getByRole("link", { name: "Components" });
    expect(link).toHaveAttribute("href", "#/dev/components");

    // jsdom does not navigate on anchor clicks; set the hash the link points to.
    act(() => {
      window.location.hash = link.getAttribute("href") ?? "";
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    });

    expect(await screen.findByTestId("showcase-light")).toBeInTheDocument();
  });

  it("hides the Components link in production builds", () => {
    vi.stubEnv("DEV", false);
    render(<App />);
    expect(screen.queryByRole("link", { name: "Components" })).not.toBeInTheDocument();
  });
});
