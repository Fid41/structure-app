import { ChevronDown } from "lucide-react";
import { useId, type SelectHTMLAttributes } from "react";
import { fieldBox } from "./styles";

export interface SelectOption {
  value: string;
  label: string;
}

export interface SelectProps extends Omit<SelectHTMLAttributes<HTMLSelectElement>, "id"> {
  label: string;
  options: SelectOption[];
  /** Label for screen readers only (compact toolbars), as `Input`. */
  hideLabel?: boolean;
}

export function Select({ label, options, hideLabel, className = "", ...rest }: SelectProps) {
  const id = useId();
  return (
    <div className={`flex min-w-0 flex-col gap-1 ${className}`}>
      <label htmlFor={id} className={hideLabel ? "sr-only" : "text-xs text-text-muted"}>
        {label}
      </label>
      <div className={`${fieldBox} relative`}>
        <select
          id={id}
          className="h-full w-full appearance-none bg-transparent pr-7 pl-2 outline-none disabled:cursor-not-allowed disabled:text-text-muted"
          {...rest}
        >
          {options.map((option) => (
            <option key={option.value} value={option.value} className="bg-surface text-text">
              {option.label}
            </option>
          ))}
        </select>
        <ChevronDown
          size={14}
          aria-hidden="true"
          className="pointer-events-none absolute right-2 text-text-muted"
        />
      </div>
    </div>
  );
}
