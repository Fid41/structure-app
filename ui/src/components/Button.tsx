import type { ButtonHTMLAttributes } from "react";
import { disabledLook, focusRing } from "./styles";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary: "bg-accent text-on-accent hover:opacity-90",
  secondary: "border border-border bg-surface text-text hover:bg-bg",
  ghost: "text-text hover:bg-bg",
  // on-accent is also AA on the danger fill in both themes (6.57:1 light, 4.97:1 dark).
  danger: "border border-danger text-danger hover:bg-danger hover:text-on-accent",
};

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
}

export function Button({ variant = "secondary", className = "", type, ...rest }: ButtonProps) {
  return (
    <button
      type={type ?? "button"}
      className={`inline-flex h-8 items-center gap-1.5 rounded px-3 text-sm font-medium ${VARIANT_CLASSES[variant]} ${focusRing} ${disabledLook} ${className}`}
      {...rest}
    />
  );
}
