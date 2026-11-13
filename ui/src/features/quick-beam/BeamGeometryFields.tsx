import { Plus, Trash2 } from "lucide-react";
import { Button } from "../../components/Button";
import { IconButton } from "../../components/IconButton";
import { NumberInput } from "../../components/NumberInput";
import { Select } from "../../components/Select";
import {
  addSpan,
  removeSpan,
  SUPPORT_TYPES,
  type PointLoadRow,
  type QuickBeamFormValues,
  type SpanRow,
  type SupportType,
} from "./formModel";

interface Props {
  values: QuickBeamFormValues;
  onChange: (values: QuickBeamFormValues) => void;
}

/** Support label as in the calc steps: A, B, C, … then S27 (display only). */
export function supportLabel(index: number): string {
  return index < 26 ? String.fromCharCode(65 + index) : `S${index + 1}`;
}

const SUPPORT_OPTIONS = SUPPORT_TYPES.map((t) => ({ value: t, label: t }));

// Rows wrap to fit the column: each field keeps at least 8rem (value + unit suffix visible),
// the remove button stays at the end of the last line. No horizontal scroll.
const ROW = "flex flex-wrap items-end gap-2";
const FIELD = "grow basis-32";

/** Spans with their characteristic UDLs, supports and point loads. */
export function BeamGeometryFields({ values, onChange }: Props) {
  const setSpan = (index: number, change: Partial<SpanRow>) =>
    onChange({
      ...values,
      spans: values.spans.map((s, i) => (i === index ? { ...s, ...change } : s)),
    });
  const setSupport = (index: number, type: SupportType) =>
    onChange({ ...values, supports: values.supports.map((s, i) => (i === index ? type : s)) });
  const setPoint = (index: number, change: Partial<PointLoadRow>) =>
    onChange({
      ...values,
      point_loads: values.point_loads.map((p, i) => (i === index ? { ...p, ...change } : p)),
    });
  const spanOptions = values.spans.map((_, i) => ({ value: String(i), label: `Span ${i + 1}` }));

  return (
    <div className="flex flex-col gap-3">
      <div className="grid grid-cols-[repeat(auto-fill,minmax(8rem,1fr))] gap-2">
        {values.supports.map((type, i) => (
          <Select
            key={i}
            label={`Support ${supportLabel(i)}`}
            options={SUPPORT_OPTIONS}
            value={type}
            onChange={(e) => setSupport(i, e.target.value as SupportType)}
          />
        ))}
      </div>
      {values.spans.map((span, i) => (
        <div key={i} className={ROW}>
          <NumberInput
            className={FIELD}
            label={`Span ${i + 1} length`}
            unit="m"
            min={0}
            value={span.length_m}
            onChange={(v) => setSpan(i, { length_m: v })}
          />
          <NumberInput
            className={FIELD}
            label={`Span ${i + 1} dead gk`}
            unit="kN/m"
            min={0}
            value={span.dead_kN_per_m}
            onChange={(v) => setSpan(i, { dead_kN_per_m: v })}
          />
          <NumberInput
            className={FIELD}
            label={`Span ${i + 1} imposed qk`}
            unit="kN/m"
            min={0}
            value={span.imposed_kN_per_m}
            onChange={(v) => setSpan(i, { imposed_kN_per_m: v })}
          />
          <IconButton
            icon={Trash2}
            label={`Remove span ${i + 1}`}
            disabled={values.spans.length <= 1}
            onClick={() => onChange(removeSpan(values, i))}
          />
        </div>
      ))}
      {values.point_loads.map((load, i) => (
        <div key={i} className={ROW}>
          <Select
            className={FIELD}
            label={`Point load ${i + 1} span`}
            options={spanOptions}
            value={String(load.span_index)}
            onChange={(e) => setPoint(i, { span_index: Number(e.target.value) })}
          />
          <NumberInput
            className={FIELD}
            label={`Point load ${i + 1} position`}
            unit="m"
            min={0}
            value={load.position_m}
            onChange={(v) => setPoint(i, { position_m: v })}
          />
          <NumberInput
            className={FIELD}
            label={`Point load ${i + 1} dead Gk`}
            unit="kN"
            min={0}
            value={load.dead_kN}
            onChange={(v) => setPoint(i, { dead_kN: v })}
          />
          <NumberInput
            className={FIELD}
            label={`Point load ${i + 1} imposed Qk`}
            unit="kN"
            min={0}
            value={load.imposed_kN}
            onChange={(v) => setPoint(i, { imposed_kN: v })}
          />
          <IconButton
            icon={Trash2}
            label={`Remove point load ${i + 1}`}
            onClick={() =>
              onChange({ ...values, point_loads: values.point_loads.filter((_, j) => j !== i) })
            }
          />
        </div>
      ))}
      <div className="flex gap-2">
        <Button onClick={() => onChange(addSpan(values))}>
          <Plus size={14} aria-hidden="true" /> Add span
        </Button>
        <Button
          onClick={() =>
            onChange({
              ...values,
              point_loads: [
                ...values.point_loads,
                { span_index: 0, position_m: null, dead_kN: null, imposed_kN: null },
              ],
            })
          }
        >
          <Plus size={14} aria-hidden="true" /> Add point load
        </Button>
      </div>
      <p className="text-xs text-text-muted">
        Loads are characteristic. Point load position is measured from the span&apos;s left support.
      </p>
    </div>
  );
}
