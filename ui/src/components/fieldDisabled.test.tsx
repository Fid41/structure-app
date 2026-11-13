import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Input } from "./Input";
import { NumberInput } from "./NumberInput";
import { Select } from "./Select";
import { fieldDisabled } from "./styles";

// Disabled fields look neutral like disabled buttons: muted background and text, not-allowed.
const WRAPPER_CLASSES = fieldDisabled.split(" ");

function expectNeutralWhenDisabled(control: HTMLElement): void {
  expect(control).toBeDisabled();
  expect(control).toHaveClass("disabled:cursor-not-allowed", "disabled:text-text-muted");
  expect(control.parentElement).toHaveClass(...WRAPPER_CLASSES);
}

describe("disabled fields", () => {
  it("styles every field box for the disabled state", () => {
    expect(WRAPPER_CLASSES).toEqual([
      "has-[:disabled]:cursor-not-allowed",
      "has-[:disabled]:bg-bg",
      "has-[:disabled]:text-text-muted",
    ]);
  });

  it("Input", () => {
    render(<Input label="Cover" unit="mm" defaultValue="25" disabled />);
    expectNeutralWhenDisabled(screen.getByLabelText("Cover"));
  });

  it("NumberInput", () => {
    render(<NumberInput label="Span" unit="mm" value={300} onChange={() => {}} disabled />);
    expectNeutralWhenDisabled(screen.getByLabelText("Span"));
  });

  it("Select", () => {
    render(
      <Select
        label="Design code"
        value="bs8110"
        onChange={() => {}}
        disabled
        options={[{ value: "bs8110", label: "BS 8110" }]}
      />,
    );
    expectNeutralWhenDisabled(screen.getByLabelText("Design code"));
  });

  it("enabled fields stay enabled", () => {
    render(<Input label="Cover" defaultValue="25" />);
    expect(screen.getByLabelText("Cover")).toBeEnabled();
  });
});
