import { X } from "lucide-react";
import { Button } from "../../components/Button";
import { IconButton } from "../../components/IconButton";
import { useErrorStore } from "./errorStore";

/** Local clock time of an error, HH:MM:SS (display only). */
function clock(time: number): string {
  const t = new Date(time);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(t.getHours())}:${pad(t.getMinutes())}:${pad(t.getSeconds())}`;
}

/** Contents of the bottom Errors panel: every reported error, newest first. */
export function ErrorsPanel() {
  const errors = useErrorStore((s) => s.errors);
  const dismiss = useErrorStore((s) => s.dismiss);
  const clearAll = useErrorStore((s) => s.clearAll);

  if (errors.length === 0) return <p className="text-text-muted">No errors.</p>;
  return (
    <div className="flex flex-col gap-2">
      <ul aria-label="Errors" className="flex flex-col gap-1">
        {errors.map((error) => (
          <li
            key={error.id}
            className="flex items-start gap-2 border-l-4 border-status-fail py-0.5 pl-2"
          >
            <span aria-hidden="true" className="text-status-fail-text">
              ✗
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-xs text-text-muted">
                {error.source} · <span className="font-mono tabular-nums">{clock(error.time)}</span>
              </p>
              <p className="text-sm break-words text-text">{error.message}</p>
            </div>
            <IconButton
              icon={X}
              label={`Dismiss: ${error.message}`}
              onClick={() => dismiss(error.id)}
            />
          </li>
        ))}
      </ul>
      <div>
        <Button variant="ghost" onClick={clearAll}>
          Clear all
        </Button>
      </div>
    </div>
  );
}
