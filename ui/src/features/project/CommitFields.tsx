// Fields that pass a value on only when it is committed: on Enter or when the field loses
// focus, never per keystroke (founder, spec 08 step 3). Selects commit on change.
import { useState, type KeyboardEvent } from "react";
import { Input } from "../../components/Input";
import { NumberInput } from "../../components/NumberInput";
import { Select, type SelectOption } from "../../components/Select";

/** What a commit returns: nothing (a local form), or whether the engine accepted it. */
export type CommitResult = Promise<boolean> | undefined;

/** When the engine refuses a commit, show the saved value again. */
function revertOnFailure(result: CommitResult, revert: () => void): void {
  if (result) void result.then((ok) => !ok && revert());
}

function onEnter(commit: () => void) {
  return (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter") commit();
  };
}

interface CommitTextProps {
  label: string;
  value: string;
  maxLength?: number | undefined;
  hideLabel?: boolean;
  onCommit: (value: string) => CommitResult;
}

export function CommitText({ label, value, maxLength, hideLabel, onCommit }: CommitTextProps) {
  const [text, setText] = useState(value);
  const [shown, setShown] = useState(value);
  if (value !== shown) {
    // The saved value changed (another commit, or a failed one reverted): show it.
    setShown(value);
    setText(value);
  }
  const commit = () => {
    const next = text.trim();
    if (next !== value) revertOnFailure(onCommit(next), () => setText(value));
  };
  return (
    <Input
      label={label}
      hideLabel={hideLabel}
      value={text}
      maxLength={maxLength}
      onChange={(event) => setText(event.target.value)}
      onBlur={commit}
      onKeyDown={onEnter(commit)}
    />
  );
}

interface CommitNumberProps {
  label: string;
  unit: string;
  value: number;
  min: number;
  max: number;
  onCommit: (value: number) => CommitResult;
  /** Told whether the field holds a complete in-range number (to block Create). */
  onValidity?: (valid: boolean) => void;
}

export function CommitNumber({
  label,
  unit,
  value,
  min,
  max,
  onCommit,
  onValidity,
}: CommitNumberProps) {
  const [entry, setEntry] = useState<number | null>(value);
  const [valid, setValid] = useState(true);
  const [shown, setShown] = useState(value);
  if (value !== shown) {
    setShown(value);
    setEntry(value);
    setValid(true);
  }
  const commit = () => {
    if (valid && entry !== null && entry !== value) {
      revertOnFailure(onCommit(entry), () => setEntry(value));
    }
  };
  return (
    <NumberInput
      label={label}
      unit={unit}
      value={entry}
      min={min}
      max={max}
      error={entry === null ? "Enter a value" : undefined}
      onChange={setEntry}
      onValidityChange={(ok) => {
        setValid(ok);
        onValidity?.(ok);
      }}
      onBlur={commit}
      onKeyDown={onEnter(commit)}
    />
  );
}

interface CommitSelectProps<T extends string | number> {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onCommit: (value: T) => void;
  disabled?: boolean;
}

/** A select over string or number values; the choice is the commit. */
export function CommitSelect<T extends string | number>({
  label,
  value,
  options,
  onCommit,
  disabled,
}: CommitSelectProps<T>) {
  const asText: SelectOption[] = options.map((o) => ({ value: String(o.value), label: o.label }));
  return (
    <Select
      label={label}
      value={String(value)}
      options={asText}
      disabled={disabled}
      onChange={(event) => {
        const picked = options.find((o) => String(o.value) === event.target.value);
        if (picked && picked.value !== value) onCommit(picked.value);
      }}
    />
  );
}

interface CommitMetresProps {
  label: string;
  /** The engine's display text of the saved value ("6.000"), shown as given. */
  text: string;
  unit?: string;
  hideLabel?: boolean;
  onCommit: (value: number) => CommitResult;
}

const DECIMAL = /^-?(\d+\.?\d*|\.\d+)$/;

/** A number field that starts from the engine's display text. On Enter or blur a changed
 * entry that reads as a decimal number is passed on; anything else shows the saved text. */
export function CommitMetres({ label, text, unit = "m", hideLabel, onCommit }: CommitMetresProps) {
  const [entry, setEntry] = useState(text);
  const [shown, setShown] = useState(text);
  if (text !== shown) {
    setShown(text);
    setEntry(text);
  }
  const commit = () => {
    const next = entry.trim();
    if (next === text) return;
    if (!DECIMAL.test(next)) {
      setEntry(text);
      return;
    }
    revertOnFailure(onCommit(Number(next)), () => setEntry(text));
  };
  return (
    <Input
      label={label}
      hideLabel={hideLabel}
      unit={unit}
      value={entry}
      inputMode="decimal"
      autoComplete="off"
      onChange={(event) => setEntry(event.target.value)}
      onBlur={commit}
      onKeyDown={onEnter(commit)}
    />
  );
}
