import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Button, type ButtonVariant } from "./Button";

const VARIANTS: ButtonVariant[] = ["primary", "secondary", "ghost", "danger"];

describe("Button", () => {
  it.each(VARIANTS)(
    "%s disabled is neutral: recessed bg fill, border, muted text, not-allowed",
    (variant) => {
      render(
        <Button variant={variant} disabled>
          Go
        </Button>,
      );
      const button = screen.getByRole("button", { name: "Go" });
      expect(button).toBeDisabled();
      expect(button).toHaveClass(
        "bg-bg",
        "border",
        "border-border",
        "text-text-muted",
        "cursor-not-allowed",
      );
      // No accent or danger fill/text/border, no hover change, no faded variant colour.
      expect(button.className).not.toMatch(
        /\b(bg|text|border)-(accent|danger|on-accent|status-fail|on-fail)\b|hover:|opacity/,
      );
    },
  );

  it("enabled variants keep their colours", () => {
    render(
      <>
        <Button variant="primary">Primary</Button>
        <Button variant="danger">Danger</Button>
      </>,
    );
    expect(screen.getByRole("button", { name: "Primary" })).toHaveClass(
      "bg-accent",
      "text-on-accent",
    );
    expect(screen.getByRole("button", { name: "Danger" })).toHaveClass("text-status-fail-text");
    expect(screen.getByRole("button", { name: "Primary" })).not.toHaveClass("cursor-not-allowed");
  });
});
