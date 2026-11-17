import { useState } from "react";
import { Input, type InputProps } from "./Input";

export interface NumberInputProps extends Omit<
  InputProps,
  "value" | "onChange" | "type" | "min" | "max" | "inputMode"
> {
  value: number | null;
  /** Called with a valid in-range number, or null when the field is emptied. */
  onChange: (value: number | null) => void;
  min?: number;
  max?: number;
  /** Called on every accepted keystroke: true when the text is a complete in-range number.
   * Lets a form tell an empty or out-of-range entry from the last value passed on. */
  onValidityChange?: (valid: boolean) => void;
}

const SIGNED_DECIMAL = /^-?\d*\.?\d*$/;
const UNSIGNED_DECIMAL = /^\d*\.?\d*$/;

function toText(value: number | null): string {
  return value === null ? "" : String(value);
}

/** null for empty text, NaN for an incomplete entry such as "-" or ".". */
function parse(text: string): number | null {
  return text === "" ? null : Number(text);
}

function rangeError(value: number, min?: number, max?: number, unit?: string): string | undefined {
  const suffix = unit ? ` ${unit}` : "";
  if (min !== undefined && value < min) return `Must be at least ${min}${suffix}`;
  if (max !== undefined && value > max) return `Must be at most ${max}${suffix}`;
  return undefined;
}

/**
 * Numeric field with a unit suffix. Keystrokes that cannot form a decimal number are
 * rejected. Out-of-range values are flagged and NOT passed on — never clamped, so an
 * engineer's input is never silently changed.
 */
export function NumberInput({
  value,
  onChange,
  min,
  max,
  unit,
  error,
  onBlur,
  onValidityChange,
  ...rest
}: NumberInputProps) {
  const [text, setText] = useState(() => toText(value));
  const [prevValue, setPrevValue] = useState(value);
  const [touched, setTouched] = useState(false);

  // Follow external value changes without clobbering what the user is typing.
  if (value !== prevValue) {
    setPrevValue(value);
    if (parse(text) !== value) setText(toText(value));
  }

  const allowNegative = min === undefined || min < 0;
  const pattern = allowNegative ? SIGNED_DECIMAL : UNSIGNED_DECIMAL;
  const parsed = parse(text);
  const incomplete = parsed !== null && Number.isNaN(parsed);
  const ownError =
    parsed === null || incomplete
      ? incomplete && touched
        ? "Enter a number"
        : undefined
      : rangeError(parsed, min, max, unit);

  return (
    <Input
      {...rest}
      type="text"
      inputMode="decimal"
      autoComplete="off"
      unit={unit}
      value={text}
      error={ownError ?? error}
      onChange={(event) => {
        const next = event.target.value;
        if (!pattern.test(next)) return;
        setText(next);
        const nextValue = parse(next);
        const valid =
          nextValue !== null && !Number.isNaN(nextValue) && !rangeError(nextValue, min, max);
        onValidityChange?.(valid);
        if (nextValue === null) {
          onChange(null);
        } else if (valid) {
          onChange(nextValue);
        }
      }}
      onBlur={(event) => {
        setTouched(true);
        onBlur?.(event);
      }}
    />
  );
}
