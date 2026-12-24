// Ribbon Underlay group content (spec 11 step 3a): the shown storey's underlay opacity
// (sent when the slider is let go) and its layers (a checklist; each tick is sent at once).
// View settings: saved with the project, never in undo.
import { ChevronDown, Layers } from "lucide-react";
import { DropdownMenu } from "radix-ui";
import { useState } from "react";
import { OpacitySlider } from "../underlay/UnderlayDialog";
import type { PlanUnderlay } from "../underlay/shownUnderlay";
import { useUnderlayStore } from "../underlay/underlayStore";

export function UnderlayControls({ underlay }: { underlay: PlanUnderlay }) {
  return (
    <div className="flex flex-col items-start gap-1 px-1">
      {/* Keyed by the saved value: a change from elsewhere (dialog, undo) resets the slider. */}
      <UnderlayOpacity key={`${underlay.id}:${underlay.opacity_percent}`} underlay={underlay} />
      <UnderlayLayers underlay={underlay} />
    </div>
  );
}

function UnderlayOpacity({ underlay }: { underlay: PlanUnderlay }) {
  const [opacity, setOpacity] = useState(underlay.opacity_percent);
  const commit = () => {
    if (opacity !== underlay.opacity_percent)
      void useUnderlayStore.getState().setView(underlay.id, { opacity_percent: opacity });
  };
  return <OpacitySlider value={opacity} onChange={setOpacity} onCommit={commit} width="w-28" />;
}

function UnderlayLayers({ underlay }: { underlay: PlanUnderlay }) {
  const hidden = underlay.layers.filter((l) => !l.shown).map((l) => l.name);
  // Sent in the drawing's layer order, as the dialog sends them.
  const toggle = (name: string, shown: boolean) =>
    void useUnderlayStore.getState().setView(underlay.id, {
      hidden_layers: underlay.layers
        .filter((l) => (l.name === name ? !shown : !l.shown))
        .map((l) => l.name),
    });
  const shownCount = underlay.layers.length - hidden.length;
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger asChild>
        <button
          type="button"
          className="inline-flex items-center gap-1 rounded px-1 py-0.5 text-xs text-text hover:bg-bg focus-visible:outline-2 focus-visible:outline-accent"
        >
          <Layers size={14} aria-hidden="true" />
          Layers ({shownCount} of {underlay.layers.length})
          <ChevronDown size={12} aria-hidden="true" />
        </button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="start"
          sideOffset={2}
          className="z-50 max-h-80 min-w-48 overflow-auto rounded border border-border bg-surface p-1 font-sans text-sm text-text shadow"
        >
          {underlay.layers.map((layer) => (
            <DropdownMenu.CheckboxItem
              key={layer.name}
              checked={layer.shown}
              onCheckedChange={(checked) => toggle(layer.name, checked)}
              onSelect={(event) => event.preventDefault()} // stays open for more ticks
              className="flex cursor-default items-center gap-2 rounded px-2 py-1 outline-none data-[highlighted]:bg-bg"
            >
              <span className="w-3 text-brand-text" aria-hidden="true">
                {layer.shown ? "✓" : ""}
              </span>
              <span className="flex-1 font-mono text-xs">{layer.name}</span>
              <span className="font-mono text-xs tabular-nums text-text-muted">
                {layer.entity_count}
              </span>
            </DropdownMenu.CheckboxItem>
          ))}
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}
