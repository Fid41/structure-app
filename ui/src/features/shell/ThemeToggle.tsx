import type { LucideIcon } from "lucide-react";
import { Monitor, Moon, Sun } from "lucide-react";
import { IconButton } from "../../components/IconButton";
import { Tooltip } from "../../components/Tooltip";
import type { ThemeMode } from "../../theme/themeStorage";
import { useTheme } from "../../theme/useTheme";

const MODES: Record<ThemeMode, { label: string; icon: LucideIcon; next: ThemeMode }> = {
  light: { label: "Light", icon: Sun, next: "dark" },
  dark: { label: "Dark", icon: Moon, next: "system" },
  system: { label: "System", icon: Monitor, next: "light" },
};

/** Cycles Light → Dark → System. The icon shows the current mode. */
export function ThemeToggle() {
  const { mode, setMode } = useTheme();
  const current = MODES[mode];
  const label = `Theme: ${current.label} (switch to ${MODES[current.next].label})`;

  return (
    <Tooltip content={`Theme: ${current.label}`}>
      <IconButton icon={current.icon} label={label} onClick={() => setMode(current.next)} />
    </Tooltip>
  );
}
