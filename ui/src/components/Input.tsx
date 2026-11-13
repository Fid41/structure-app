import { useId, type InputHTMLAttributes } from "react";
import { fieldBox, fieldInvalid } from "./styles";

export interface InputProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "id"> {
  label: string;
  /** Display-only unit text after the field, e.g. "mm". Never converts values. */
  unit?: string;
  /** Message shown under the field; marks the field invalid. */
  error?: string;
}

export function Input({ label, unit, error, className = "", ...rest }: InputProps) {
  const id = useId();
  const errorId = `${id}-error`;
  return (
    <div className={`flex flex-col gap-1 ${className}`}>
      <label htmlFor={id} className="text-xs text-text-muted">
        {label}
      </label>
      <div className={`${fieldBox} ${error ? fieldInvalid : ""}`}>
        <input
          id={id}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? errorId : undefined}
          className="h-full min-w-0 flex-1 bg-transparent px-2 outline-none disabled:cursor-not-allowed disabled:text-text-muted"
          {...rest}
        />
        {unit && (
          <span className="pr-2 font-mono text-xs text-text-muted" data-testid="unit-suffix">
            {unit}
          </span>
        )}
      </div>
      {error && (
        <p id={errorId} className="text-xs text-status-fail">
          ✗ {error}
        </p>
      )}
    </div>
  );
}
