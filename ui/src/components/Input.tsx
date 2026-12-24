import { useId, type InputHTMLAttributes } from "react";
import { fieldBox, fieldInvalid } from "./styles";

export interface InputProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "id"> {
  label: string;
  /** Display-only unit text after the field, e.g. "mm". Never converts values. */
  unit?: string;
  /** Message shown under the field; marks the field invalid. */
  error?: string;
  /** Keep the label for screen readers only (table cells, where the column says it). */
  hideLabel?: boolean;
}

export function Input({ label, unit, error, hideLabel, className = "", ...rest }: InputProps) {
  const id = useId();
  const errorId = `${id}-error`;
  return (
    <div className={`flex min-w-0 flex-col gap-1 ${className}`}>
      <label htmlFor={id} className={hideLabel ? "sr-only" : "text-xs text-text-muted"}>
        {label}
      </label>
      <div className={`${fieldBox} ${error ? fieldInvalid : ""}`}>
        <input
          id={id}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? errorId : undefined}
          className="h-full w-0 min-w-0 flex-1 bg-transparent px-2 outline-none disabled:cursor-not-allowed disabled:text-text-muted"
          {...rest}
        />
        {unit && (
          <span
            className="shrink-0 pr-2 font-mono text-xs whitespace-nowrap text-text-muted"
            data-testid="unit-suffix"
          >
            {unit}
          </span>
        )}
      </div>
      {error && (
        <p id={errorId} className="text-xs text-status-fail-text">
          ✗ {error}
        </p>
      )}
    </div>
  );
}
