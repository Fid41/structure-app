import type { ButtonHTMLAttributes } from "react";
import { focusRing } from "./styles";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary: "bg-accent text-on-accent hover:opacity-90",
  secondary: "border border-border bg-surface text-text hover:bg-bg",
  ghost: "text-text hover:bg-bg",
  // Destructive (spec 28): outline in the fail colour; the solid (hover) fill is status/fail
  // with on-fail text, at least 4.5:1 in both themes (contrast test).
  danger: "border border-status-fail text-status-fail-text hover:bg-status-fail hover:text-on-fail",
};

// Disabled is neutral for every variant: no accent or danger colour, no hover change. The bg
// fill (as on disabled fields) reads as recessed against the surface, so a disabled button
// does not look like an enabled secondary one. text-muted on bg stays ≥ 4.5:1 (contrast.test.ts).
export const DISABLED_BUTTON_CLASSES =
  "border border-border bg-bg text-text-muted cursor-not-allowed";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
}

export function Button({
  variant = "secondary",
  className = "",
  type,
  disabled,
  ...rest
}: ButtonProps) {
  const look = disabled ? DISABLED_BUTTON_CLASSES : VARIANT_CLASSES[variant];
  return (
    <button
      type={type ?? "button"}
      disabled={disabled}
      className={`inline-flex h-8 items-center gap-1.5 rounded px-3 text-sm font-medium ${look} ${focusRing} ${className}`}
      {...rest}
    />
  );
}
