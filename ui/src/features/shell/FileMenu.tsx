// The File button at the left of the tab row (unit 3.5g-1, like Revit's File tab): it
// replaces the native File/Edit/View/Window menu on Windows and Linux.
import { ChevronDown, ChevronRight } from "lucide-react";
import { DropdownMenu } from "radix-ui";
import { useState, type ReactNode } from "react";
import { focusRing } from "../../components/styles";
import { useProjectStore, type RecoveryInfo } from "../project/projectStore";
import { RecoverModal } from "../start/RecoverModal";
import { quitApp } from "./appWindow";
import { newProject, openProject, saveProject, saveProjectAs } from "./fileActions";

const ITEM =
  "flex cursor-default items-center gap-6 rounded px-2 py-1 outline-none data-[disabled]:text-text-muted data-[highlighted]:bg-bg";
const CONTENT =
  "z-50 min-w-56 rounded border border-border bg-surface p-1 font-sans text-sm text-text shadow";
// The Settings window is the next part of this unit.
const SETTINGS_REASON = "Settings… comes in unit 3.5g-3";

export function FileMenu() {
  const opened = useProjectStore((s) => s.opened);
  const recent = useProjectStore((s) => s.recent);
  const busy = useProjectStore((s) => s.busy);
  const [recovering, setRecovering] = useState<{ path: string; info: RecoveryInfo } | null>(null);
  const noProject = opened === null;

  return (
    <>
      <DropdownMenu.Root>
        <DropdownMenu.Trigger asChild>
          <button
            type="button"
            className={`flex h-9 shrink-0 items-center gap-1 rounded-sm bg-accent px-3 text-sm font-medium text-on-accent hover:opacity-90 ${focusRing}`}
          >
            File
            <ChevronDown size={14} aria-hidden="true" />
          </button>
        </DropdownMenu.Trigger>
        <DropdownMenu.Portal>
          <DropdownMenu.Content align="start" sideOffset={2} className={CONTENT}>
            <Item
              label="New project…"
              keys="Ctrl+N"
              disabled={busy}
              onSelect={() => void newProject()}
            />
            <Item label="Open…" keys="Ctrl+O" disabled={busy} onSelect={openProject} />
            <DropdownMenu.Sub>
              <DropdownMenu.SubTrigger className={ITEM}>
                <span className="flex-1">Recent projects</span>
                <ChevronRight size={14} aria-hidden="true" />
              </DropdownMenu.SubTrigger>
              <DropdownMenu.Portal>
                <DropdownMenu.SubContent sideOffset={4} className={CONTENT}>
                  {recent.length === 0 ? (
                    <DropdownMenu.Item disabled className={ITEM}>
                      No recent projects
                    </DropdownMenu.Item>
                  ) : (
                    recent.map((item) => (
                      <DropdownMenu.Item
                        key={item.path}
                        disabled={busy || item.missing}
                        title={item.path}
                        onSelect={() => void useProjectStore.getState().openProject(item.path)}
                        className={ITEM}
                      >
                        <span className="flex-1">{item.name || item.path}</span>
                        {item.missing && <span className="text-xs">✗ File not found</span>}
                      </DropdownMenu.Item>
                    ))
                  )}
                </DropdownMenu.SubContent>
              </DropdownMenu.Portal>
            </DropdownMenu.Sub>
            <DropdownMenu.Separator className="my-1 h-px bg-border" />
            <Item label="Save" keys="Ctrl+S" disabled={noProject || busy} onSelect={saveProject} />
            <Item
              label="Save As…"
              keys="Ctrl+Shift+S"
              disabled={noProject || busy}
              onSelect={saveProjectAs}
            />
            <Item
              label="Recover…"
              disabled={busy}
              onSelect={() =>
                void useProjectStore
                  .getState()
                  .chooseToRecover()
                  .then((target) => target && setRecovering(target))
              }
            />
            <Item
              label="Close project"
              disabled={noProject || busy}
              onSelect={() => void useProjectStore.getState().closeProject()}
            />
            <DropdownMenu.Separator className="my-1 h-px bg-border" />
            <Item label="Settings…" keys="Ctrl+," disabled reason={SETTINGS_REASON} />
            <Item label="Exit" disabled={!window.appWindow} onSelect={quitApp} />
          </DropdownMenu.Content>
        </DropdownMenu.Portal>
      </DropdownMenu.Root>
      <RecoverModal
        target={recovering}
        onClose={() => setRecovering(null)}
        onRecover={(path, backup) => {
          setRecovering(null);
          void useProjectStore.getState().recoverProject(path, backup);
        }}
      />
    </>
  );
}

function Item(props: {
  label: string;
  keys?: string;
  disabled?: boolean;
  reason?: string;
  onSelect?: () => void;
}): ReactNode {
  return (
    <DropdownMenu.Item
      disabled={props.disabled}
      title={props.reason}
      aria-keyshortcuts={props.keys?.replace("Ctrl", "Control")}
      onSelect={props.onSelect}
      className={ITEM}
    >
      <span className="flex-1">{props.label}</span>
      {props.keys && <span className="font-mono text-xs text-text-muted">{props.keys}</span>}
    </DropdownMenu.Item>
  );
}
