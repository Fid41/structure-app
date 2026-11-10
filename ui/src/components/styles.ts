/** Shared class lists so every control has the same focus ring and field look. */
export const focusRing =
  "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";

export const fieldBox =
  "flex h-8 items-center rounded border border-border bg-surface text-sm text-text " +
  "focus-within:border-accent";

export const fieldInvalid = "border-status-fail focus-within:border-status-fail";

export const disabledLook = "disabled:cursor-not-allowed disabled:opacity-50";
