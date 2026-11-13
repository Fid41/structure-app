import type { LucideIcon } from "lucide-react";
import type { ButtonHTMLAttributes } from "react";
import { disabledLook, focusRing } from "./styles";

export interface IconButtonProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children"> {
  icon: LucideIcon;
  /** Required: an icon-only button needs an accessible name. */
  label: string;
}

export function IconButton({ icon: Icon, label, className = "", type, ...rest }: IconButtonProps) {
  return (
    <button
      type={type ?? "button"}
      aria-label={label}
      title={label}
      className={`inline-flex size-8 shrink-0 items-center justify-center rounded text-text-muted hover:bg-bg hover:text-text ${focusRing} ${disabledLook} ${className}`}
      {...rest}
    >
      <Icon size={16} aria-hidden="true" />
    </button>
  );
}
