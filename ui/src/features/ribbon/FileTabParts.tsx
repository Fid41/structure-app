// The File tab's parts that are not plain commands (spec 28; they were in the File menu,
// unit 3.5g-1): the Recent projects dropdown and the Recover dialog, mounted once.
import { ChevronDown, History } from "lucide-react";
import { DropdownMenu } from "radix-ui";
import { create } from "zustand";
import { focusRing } from "../../components/styles";
import { useProjectStore, type RecoveryInfo } from "../project/projectStore";
import { RecoverModal } from "../start/RecoverModal";

type RecoverTarget = { path: string; info: RecoveryInfo } | null;

const useRecoverStore = create<{ target: RecoverTarget; set: (t: RecoverTarget) => void }>(
  (set) => ({ target: null, set: (target) => set({ target }) }),
);

/** Recover…: choose a project file, then pick a snapshot in the dialog. */
export function startRecover(): void {
  void useProjectStore
    .getState()
    .chooseToRecover()
    .then((target) => target && useRecoverStore.getState().set(target));
}

export function RecoverHost() {
  const target = useRecoverStore((s) => s.target);
  const close = () => useRecoverStore.getState().set(null);
  return (
    <RecoverModal
      target={target}
      onClose={close}
      onRecover={(path, backup) => {
        close();
        void useProjectStore.getState().recoverProject(path, backup);
      }}
    />
  );
}

const ITEM =
  "flex cursor-default items-center gap-6 rounded px-2 py-1 outline-none data-[disabled]:text-text-muted data-[highlighted]:bg-bg";

export function RecentProjects() {
  const recent = useProjectStore((s) => s.recent);
  const busy = useProjectStore((s) => s.busy);
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger asChild>
        <button
          type="button"
          className={`inline-flex h-16 min-w-14 flex-col items-center justify-center gap-1 rounded px-1.5 text-text hover:bg-bg ${focusRing}`}
        >
          <History size={22} aria-hidden="true" />
          <span className="flex items-center whitespace-nowrap text-xs leading-tight">
            Recent projects
            <ChevronDown size={12} aria-hidden="true" />
          </span>
        </button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="start"
          sideOffset={2}
          className="z-50 min-w-56 rounded border border-border bg-surface p-1 font-sans text-sm text-text shadow"
        >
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
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}
