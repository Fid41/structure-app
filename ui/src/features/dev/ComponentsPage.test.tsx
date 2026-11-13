import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { App } from "../../App";
import { AppProviders } from "../../test/AppProviders";
import { ComponentsPage } from "./ComponentsPage";

afterEach(() => {
  window.location.hash = "";
});

describe("ComponentsPage", () => {
  it("renders every component in a light and a dark scope", () => {
    render(<ComponentsPage />, { wrapper: AppProviders });

    for (const theme of ["light", "dark"]) {
      const scope = screen.getByTestId(`showcase-${theme}`);
      expect(scope).toHaveAttribute("data-theme", theme);
      const panel = within(scope);
      expect(panel.getByRole("button", { name: "Primary" })).toBeInTheDocument();
      expect(panel.getByRole("button", { name: "Add" })).toBeInTheDocument();
      expect(panel.getByLabelText("Span")).toHaveValue("6000");
      expect(panel.getByLabelText("Design code")).toBeInTheDocument();
      expect(panel.getByLabelText("Braced structure")).toBeChecked();
      expect(panel.getAllByText("Override fail")).toHaveLength(2); // colour row + greyscale row
      expect(panel.getByTestId("badges-greyscale")).toHaveClass("grayscale");
      expect(panel.getByLabelText("Disabled input")).toBeDisabled();
      expect(panel.getByLabelText("Disabled select")).toBeDisabled();
      expect(panel.getByRole("region", { name: "Properties" })).toBeInTheDocument();
      expect(panel.getByRole("table", { name: "Demo elements" })).toBeInTheDocument();
      expect(panel.getByRole("tab", { name: "Flexure" })).toBeInTheDocument();
      expect(panel.getByRole("button", { name: "Open modal" })).toBeInTheDocument();
      expect(panel.getByRole("button", { name: "Info toast" })).toBeInTheDocument();
      expect(panel.getByRole("region", { name: "Errors" })).toBeInTheDocument();
      expect(panel.getByRole("region", { name: "Failures" })).toBeInTheDocument();
      expect(panel.getByRole("region", { name: "Diagrams" })).toBeInTheDocument();
    }
  });

  it("has a page theme switch that changes the app theme", () => {
    render(<ComponentsPage />, { wrapper: AppProviders });

    fireEvent.change(screen.getByLabelText("Page theme (overlays and app)"), {
      target: { value: "dark" },
    });

    expect(document.documentElement.dataset.theme).toBe("dark");
  });

  it("is reachable at #/dev/components in dev builds", async () => {
    window.location.hash = "#/dev/components";
    render(<App />, { wrapper: AppProviders });

    expect(await screen.findByTestId("showcase-dark")).toBeInTheDocument();
  });
});
