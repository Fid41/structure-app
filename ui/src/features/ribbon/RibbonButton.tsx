// One ribbon command (unit 3.5g-2): a large icon with its label under it, or a small icon
// (tooltip only) once the ribbon is short of room. The tooltip names the command and its
// shortcut and, when it is unavailable, why. A disabled button gets no pointer or focus
// events, so a focusable wrapper carries the tooltip (as the tab row's model actions).
import type { LucideIcon } from "lucide-react";
import { useId, type ReactNode } from "react";
import { focusRing } from "../../components/styles";
import { Tooltip } from "../../components/Tooltip";

export interface RibbonCommand {
  id: string;
  label: string;
  icon: LucideIcon;
  keys?: string;
  /** Why the command is unavailable; null or missing = available. */
  disabledReason?: string | null;
  /** A toggle or the active tool. */
  pressed?: boolean;
  /** Extra tooltip text (how a command is used). */
  hint?: string;
  run: () => void;
}

export function tooltipText(command: RibbonCommand): string {
  const name = command.keys ? `${command.label} (${command.keys})` : command.label;
  const extra = command.disabledReason ?? command.hint;
  return extra ? `${name}: ${extra}` : name;
}

export function RibbonButton({ command, small }: { command: RibbonCommand; small: boolean }) {
  const reasonId = useId();
  const Icon = command.icon;
  const disabled = Boolean(command.disabledReason);
  const look = disabled
    ? "text-text-muted opacity-60"
    : command.pressed
      ? "bg-selection text-brand-text"
      : "text-text hover:bg-bg";
  const shape = small
    ? "size-8 justify-center"
    : "h-16 min-w-14 flex-col justify-center gap-1 px-1.5";
  const button = (
    <button
      type="button"
      aria-label={small ? command.label : undefined}
      aria-pressed={command.pressed}
      aria-keyshortcuts={command.keys?.replace("Ctrl", "Control")}
      aria-describedby={disabled ? reasonId : undefined}
      disabled={disabled}
      onClick={command.run}
      className={`inline-flex shrink-0 items-center rounded ${shape} ${look} ${
        disabled ? "pointer-events-none" : focusRing
      }`}
    >
      <Icon size={small ? 16 : 22} aria-hidden="true" className="shrink-0" />
      {!small && <span className="whitespace-nowrap text-xs leading-tight">{command.label}</span>}
    </button>
  );
  let content: ReactNode = button;
  if (disabled) {
    content = (
      <span tabIndex={0} className={`inline-flex cursor-not-allowed rounded ${focusRing}`}>
        {button}
        <span id={reasonId} className="sr-only">
          {command.disabledReason}
        </span>
      </span>
    );
  }
  return <Tooltip content={tooltipText(command)}>{content}</Tooltip>;
}
