import { useEngineStatus, type EngineStatus as Status } from "./useEngineStatus";

const LABELS: Record<Status, string> = {
  connecting: "⟳ Connecting to engine…",
  connected: "✓ Engine connected",
  not_responding: "✗ Engine not responding",
};

export function EngineStatus() {
  const status = useEngineStatus();
  return (
    <p role="status" data-status={status}>
      {LABELS[status]}
    </p>
  );
}
