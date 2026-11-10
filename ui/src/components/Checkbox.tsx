import { useId, type InputHTMLAttributes } from "react";

export interface CheckboxProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "id" | "type"> {
  label: string;
}

export function Checkbox({ label, className = "", ...rest }: CheckboxProps) {
  const id = useId();
  return (
    <div className={`inline-flex items-center gap-2 ${className}`}>
      <input
        id={id}
        type="checkbox"
        className="size-4 accent-accent disabled:cursor-not-allowed disabled:opacity-50"
        {...rest}
      />
      <label htmlFor={id} className="text-sm text-text">
        {label}
      </label>
    </div>
  );
}
