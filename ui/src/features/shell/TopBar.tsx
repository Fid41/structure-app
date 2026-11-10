import { Button } from "../../components/Button";
import { Select } from "../../components/Select";
import { ThemeToggle } from "./ThemeToggle";

/** Placeholders until a project exists (spec 08). Actions are wired by later specs. */
const ACTIONS = ["Validate", "Analyse", "Design", "Re-run out-of-date", "PDF"] as const;

export function TopBar() {
  return (
    <header className="flex items-end gap-3 border-b border-border bg-surface px-3 py-2 text-text">
      <h1 className="self-center text-sm font-semibold">Untitled project</h1>
      <span className="self-center rounded border border-border px-2 py-0.5 text-xs text-text-muted">
        No code
      </span>
      <Select
        label="Storey"
        options={[{ value: "", label: "No storeys" }]}
        disabled
        className="w-40"
      />
      <div className="ml-auto flex items-center gap-2" role="toolbar" aria-label="Model actions">
        {ACTIONS.map((action) => (
          <Button key={action} variant={action === "Design" ? "primary" : "secondary"} disabled>
            {action}
          </Button>
        ))}
      </div>
      <div className="self-center border-l border-border pl-2">
        <ThemeToggle />
      </div>
    </header>
  );
}
