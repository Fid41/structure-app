import { ChevronDown, ChevronRight } from "lucide-react";
import { useId, useState } from "react";
import { focusRing } from "../../components/styles";
import { useToast } from "../../components/toastContext";
import { useErrorStore } from "../errors/errorStore";
import { groupLabel, groupSteps, isFailing, stepLocation, type StepGroup } from "./grouping";
import { StepRow } from "./StepRow";
import type { CalcStep } from "./types";

/** Copies text to the clipboard with a notice; a failure goes to Messages. */
export function useCopy(): (text: string, what: string) => void {
  const toast = useToast();
  const reportError = useErrorStore((s) => s.report);
  return (text, what) => {
    const clipboard = typeof navigator === "undefined" ? undefined : navigator.clipboard;
    if (!clipboard) {
      reportError("Calc panel", `Could not copy ${what}: clipboard unavailable`);
      return;
    }
    clipboard.writeText(text).then(
      () => toast({ tone: "info", message: `Copied ${what}` }),
      () => reportError("Calc panel", `Could not copy ${what}`),
    );
  };
}

export interface StepListProps {
  steps: readonly CalcStep[];
  onCopy: (step: CalcStep) => void;
  /** Display names for location parts of step ids (e.g. storey id → storey name). */
  locationNames?: Readonly<Record<string, string>>;
}

/** Calc steps in collapsible groups with section headings (shared by the design result
 * panel and the analysis trace). */
export function StepList({ steps, onCopy, locationNames }: StepListProps) {
  return groupSteps(steps).map((group) => (
    <Group key={group.name} group={group} onCopy={onCopy} locationNames={locationNames} />
  ));
}

function Group({
  group,
  onCopy,
  locationNames,
}: {
  group: StepGroup;
  onCopy: (step: CalcStep) => void;
  locationNames: Readonly<Record<string, string>> | undefined;
}) {
  const [open, setOpen] = useState(false);
  const listId = useId();
  const failCount = group.steps.filter(isFailing).length;
  const Chevron = open ? ChevronDown : ChevronRight;
  const locationOf = (step: CalcStep) => stepLocation(step, locationNames);
  return (
    <section aria-label={groupLabel(group.name)} className="border-t border-border pt-2">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={listId}
        onClick={() => setOpen(!open)}
        className={`flex w-full items-center gap-1.5 rounded text-left text-sm font-semibold ${focusRing}`}
      >
        <Chevron size={16} aria-hidden="true" />
        <span>{groupLabel(group.name)}</span>
        <span className="text-xs font-normal text-text-muted">({group.steps.length})</span>
        {failCount > 0 && (
          <span className="ml-auto text-xs font-normal text-status-fail-text">
            ✗ {failCount} failing
          </span>
        )}
      </button>
      {open && (
        <ul id={listId} className="mt-1 flex flex-col">
          {group.steps.map((step, index) => {
            const location = locationOf(step);
            const previous = index > 0 ? locationOf(group.steps[index - 1] as CalcStep) : null;
            return [
              location !== null && (index === 0 || location !== previous) && (
                <li
                  key={`${step.id}:location`}
                  className="mt-2 text-xs font-semibold text-text-muted"
                  role="presentation"
                >
                  {location}
                </li>
              ),
              <StepRow key={step.id} step={step} onCopy={onCopy} />,
            ];
          })}
        </ul>
      )}
    </section>
  );
}
