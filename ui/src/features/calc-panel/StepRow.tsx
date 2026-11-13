import { Copy } from "lucide-react";
import { IconButton } from "../../components/IconButton";
import { comparatorText, withUnit } from "./plainText";
import type { CalcStep } from "./types";

interface StepRowProps {
  step: CalcStep;
  onCopy: (step: CalcStep) => void;
}

/** One calc step: title · clause · formula · substituted · result with unit · ✓/✗. */
export function StepRow({ step, onCopy }: StepRowProps) {
  const check = step.check;
  const failing = check?.status === "fail";
  return (
    <li
      data-step-id={step.id}
      data-check={check?.status ?? "none"}
      className={`flex gap-2 border-l-2 py-1.5 pl-2 ${failing ? "border-status-fail" : "border-transparent"}`}
    >
      <div className="min-w-0 flex-1">
        <div className={`text-sm font-medium ${failing ? "text-status-fail" : "text-text"}`}>
          {step.title}
        </div>
        <div className="text-xs text-text-muted">{step.clause}</div>
        <div className="mt-0.5 font-mono text-xs break-words text-text">
          {step.formula && <div>{step.formula}</div>}
          {step.substituted && <div>{step.substituted}</div>}
          <div className="flex flex-wrap items-baseline gap-x-3">
            <span>= {withUnit(step.value_text, step.unit_text)}</span>
            {check && check.status !== "info" && (
              <span className={failing ? "text-status-fail" : "text-status-pass"}>
                <span aria-hidden="true">{failing ? "✗" : "✓"}</span>
                <span className="sr-only">{failing ? "Fails" : "Passes"}:</span> {step.value_text}{" "}
                {comparatorText(check.comparator)} {withUnit(check.limit_text, step.unit_text)}
              </span>
            )}
          </div>
        </div>
      </div>
      <IconButton
        icon={Copy}
        label={`Copy step: ${step.title}`}
        className="shrink-0"
        onClick={() => onCopy(step)}
      />
    </li>
  );
}
