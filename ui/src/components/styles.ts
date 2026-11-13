/** Shared class lists so every control has the same focus ring and field look. */
export const focusRing =
  "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";

// A field whose control is disabled: muted background and text, not-allowed cursor.
// text-muted on bg stays ≥ 4.5:1 in both themes (contrast.test.ts).
export const fieldDisabled =
  "has-[:disabled]:cursor-not-allowed has-[:disabled]:bg-bg has-[:disabled]:text-text-muted";

export const fieldBox =
  "flex h-8 items-center rounded border border-border bg-surface text-sm text-text " +
  "focus-within:border-accent " +
  fieldDisabled;

export const fieldInvalid = "border-status-fail focus-within:border-status-fail";

export const disabledLook = "disabled:cursor-not-allowed disabled:opacity-50";
