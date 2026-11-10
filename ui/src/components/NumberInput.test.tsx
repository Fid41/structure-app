import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { NumberInput, type NumberInputProps } from "./NumberInput";

type HarnessProps = Partial<Omit<NumberInputProps, "onChange">> & {
  onValue?: (value: number | null) => void;
};

function Harness({ value: initial = null, onValue, ...rest }: HarnessProps) {
  const [value, setValue] = useState<number | null>(initial);
  return (
    <NumberInput
      label="Span"
      unit="mm"
      {...rest}
      value={value}
      onChange={(next) => {
        setValue(next);
        onValue?.(next);
      }}
    />
  );
}

const field = () => screen.getByLabelText<HTMLInputElement>("Span");
const type = (text: string) => fireEvent.change(field(), { target: { value: text } });

describe("NumberInput", () => {
  it("shows the unit suffix next to the field", () => {
    render(<Harness unit="kN/m²" />);
    expect(screen.getByTestId("unit-suffix")).toHaveTextContent("kN/m²");
  });

  it("shows the initial value", () => {
    render(<Harness value={6000} />);
    expect(field()).toHaveValue("6000");
  });

  it("accepts decimals and reports the number", () => {
    const onValue = vi.fn();
    render(<Harness onValue={onValue} />);

    type("12.5");

    expect(field()).toHaveValue("12.5");
    expect(onValue).toHaveBeenLastCalledWith(12.5);
  });

  it.each(["abc", "12a", "1e3", "1.2.3", "1,5", " 5"])("rejects non-numeric input %j", (text) => {
    const onValue = vi.fn();
    render(<Harness value={100} onValue={onValue} />);

    type(text);

    expect(field()).toHaveValue("100");
    expect(onValue).not.toHaveBeenCalled();
  });

  it("accepts a negative number when min allows it", () => {
    const onValue = vi.fn();
    render(<Harness onValue={onValue} />);

    type("-3");

    expect(onValue).toHaveBeenLastCalledWith(-3);
  });

  it("rejects a minus sign when min is zero or more", () => {
    render(<Harness min={0} value={5} />);

    type("-5");

    expect(field()).toHaveValue("5");
  });

  it("reports null when the field is emptied", () => {
    const onValue = vi.fn();
    render(<Harness value={250} onValue={onValue} />);

    type("");

    expect(onValue).toHaveBeenLastCalledWith(null);
  });

  it("flags a value below min and does not pass it on (no clamping)", () => {
    const onValue = vi.fn();
    render(<Harness min={100} onValue={onValue} />);

    type("50");

    expect(field()).toHaveValue("50");
    expect(field()).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByText(/Must be at least 100 mm/)).toBeInTheDocument();
    expect(onValue).not.toHaveBeenCalled();
  });

  it("flags a value above max and does not pass it on", () => {
    const onValue = vi.fn();
    render(<Harness max={10} unit="kN/m²" onValue={onValue} />);

    type("12");

    expect(screen.getByText(/Must be at most 10 kN\/m²/)).toBeInTheDocument();
    expect(onValue).not.toHaveBeenCalled();
  });

  it("clears the range error once the value is back in range", () => {
    const onValue = vi.fn();
    render(<Harness min={100} max={500} onValue={onValue} />);

    type("50");
    type("150");

    expect(field()).not.toHaveAttribute("aria-invalid");
    expect(onValue).toHaveBeenLastCalledWith(150);
  });

  it("flags an incomplete entry such as '-' after leaving the field", () => {
    const onValue = vi.fn();
    render(<Harness onValue={onValue} />);

    type("-");
    expect(field()).not.toHaveAttribute("aria-invalid");
    fireEvent.blur(field());

    expect(screen.getByText(/Enter a number/)).toBeInTheDocument();
    expect(onValue).not.toHaveBeenCalled();
  });

  it("follows a new value from the parent", () => {
    const { rerender } = render(<NumberInput label="Span" value={100} onChange={() => {}} />);

    rerender(<NumberInput label="Span" value={200} onChange={() => {}} />);

    expect(field()).toHaveValue("200");
  });
});
