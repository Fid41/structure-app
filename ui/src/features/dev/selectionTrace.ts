// Development builds only (imported behind import.meta.env.DEV): every selection change with
// the event being handled and its call stack, kept on window.__selectionTrace so a real-app
// check can read who changed the selection.
import { useSelectionStore } from "../selection/selectionStore";

interface TraceEntry {
  at: number;
  from: string[];
  to: string[];
  event: string | null;
  target: string | null;
  stack: string;
}

declare global {
  interface Window {
    __selectionTrace?: TraceEntry[];
  }
}

const trace: TraceEntry[] = [];
window.__selectionTrace = trace;
useSelectionStore.subscribe((state, previous) => {
  if (state.selectedIds === previous.selectedIds) return;
  const event = window.event;
  const target = event?.target instanceof Element ? event.target : null;
  trace.push({
    at: Math.round(performance.now()),
    from: previous.selectedIds,
    to: state.selectedIds,
    event: event?.type ?? null,
    target: target ? `${target.tagName}.${target.className}`.slice(0, 120) : null,
    stack: new Error().stack ?? "",
  });
});
