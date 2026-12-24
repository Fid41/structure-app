// Start screen (spec 08 §2): New project · Open · Recent (last 10) · Recover. Shown in the
// main area while no project is open; Quick Design stays available from the sidebar.
import { FilePlus, FolderOpen, History, X } from "lucide-react";
import { useState } from "react";
import { Button } from "../../components/Button";
import { IconButton } from "../../components/IconButton";
import type { RecentItem } from "../project/bridge";
import { useProjectStore, type RecoveryInfo } from "../project/projectStore";
import { useLayoutStore } from "../shell/layoutStore";
import { RecoverModal, snapshotTime } from "./RecoverModal";

export function StartScreen() {
  const recent = useProjectStore((s) => s.recent);
  const recovery = useProjectStore((s) => s.recovery);
  const busy = useProjectStore((s) => s.busy);
  const openProject = useProjectStore((s) => s.openProject);
  const recoverProject = useProjectStore((s) => s.recoverProject);
  const chooseToRecover = useProjectStore((s) => s.chooseToRecover);
  const setMainView = useLayoutStore((s) => s.setMainView);
  const [recovering, setRecovering] = useState<{ path: string; info: RecoveryInfo } | null>(null);

  return (
    <section
      aria-label="Start"
      className="flex min-h-0 min-w-0 flex-1 flex-col overflow-y-auto bg-bg p-6 text-text"
    >
      <div className="flex w-full max-w-3xl flex-col gap-6">
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" disabled={busy} onClick={() => setMainView("newProject")}>
            <FilePlus size={16} aria-hidden="true" /> New project
          </Button>
          <Button disabled={busy} onClick={() => void openProject()}>
            <FolderOpen size={16} aria-hidden="true" /> Open…
          </Button>
          <Button
            disabled={busy}
            onClick={() => void chooseToRecover().then((target) => target && setRecovering(target))}
          >
            <History size={16} aria-hidden="true" /> Recover…
          </Button>
        </div>

        <div className="flex flex-col gap-2">
          <h2 className="text-sm font-semibold">Recent projects</h2>
          {recent.length === 0 ? (
            <p className="text-sm text-text-muted">No recent projects.</p>
          ) : (
            <ul aria-label="Recent projects" className="flex flex-col gap-1">
              {recent.map((item) => (
                <RecentRow
                  key={item.path}
                  item={item}
                  info={recovery[item.path]}
                  busy={busy}
                  onRecover={(info) => setRecovering({ path: item.path, info })}
                />
              ))}
            </ul>
          )}
        </div>
      </div>
      <RecoverModal
        target={recovering}
        onClose={() => setRecovering(null)}
        onRecover={(path, backup) => {
          setRecovering(null);
          void recoverProject(path, backup);
        }}
      />
    </section>
  );
}

interface RecentRowProps {
  item: RecentItem;
  info: RecoveryInfo | undefined;
  busy: boolean;
  onRecover: (info: RecoveryInfo) => void;
}

function RecentRow({ item, info, busy, onRecover }: RecentRowProps) {
  const openProject = useProjectStore((s) => s.openProject);
  const removeRecent = useProjectStore((s) => s.removeRecent);
  const crashed = info?.lock === "crashed";
  const inUse = info?.lock === "in_use";

  return (
    <li
      aria-label={item.name || item.path}
      className="flex items-center gap-3 rounded border border-border bg-surface px-3 py-2"
    >
      <div className="flex min-w-0 flex-1 flex-col">
        <span className="truncate text-sm font-medium">{item.name || "Untitled"}</span>
        <span className="truncate font-mono text-xs text-text-muted">{item.path}</span>
        <span className="text-xs text-text-muted">Last opened {snapshotTime(item.opened_at)}</span>
        {item.missing && <span className="text-xs text-status-fail-text">✗ File not found</span>}
        {crashed && (
          <span className="text-xs">
            {/* Amber is too light for text: glyph in amber, words in the text colour. */}
            <span className="text-status-warn-text">⟳</span> Did not close cleanly
          </span>
        )}
        {inUse && <span className="text-xs text-text-muted">– Open in another window</span>}
      </div>
      <div className="flex shrink-0 items-center gap-2">
        {!item.missing && (
          <Button disabled={busy || inUse} onClick={() => void openProject(item.path)}>
            {crashed ? "Open latest autosave" : "Open"}
          </Button>
        )}
        {crashed && info && (
          <Button disabled={busy} onClick={() => onRecover(info)}>
            Recover snapshot…
          </Button>
        )}
        <IconButton
          icon={X}
          label={`Remove ${item.name || item.path} from the list`}
          onClick={() => void removeRecent(item.path)}
        />
      </div>
    </li>
  );
}
