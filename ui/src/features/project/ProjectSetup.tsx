// Project setup (spec 08 §2): name, client, engineer, design code with its edition or
// National Annex, materials, covers by element type, exposure, bar mark, display units.
// "new" collects the settings for Create…; "edit" applies each committed field to the open
// project through the engine (autosaved). Limits, choices and defaults come from the engine.
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { Checkbox } from "../../components/Checkbox";
import { useRef, useState, type ReactNode } from "react";
import { Button } from "../../components/Button";
import { Modal } from "../../components/Modal";
import { useToast } from "../../components/toastContext";
import { useLayoutStore } from "../shell/layoutStore";
import { useAppSettingsStore, withAppDefaults } from "../settings/appSettings";
import { CommitNumber, CommitSelect, CommitText, type CommitResult } from "./CommitFields";
import { useProjectStore } from "./projectStore";
import {
  choices,
  defaultSettings,
  numberLimits,
  sizeLimits,
  textMaxLength,
  type DesignCode,
  type ProjectSettings,
} from "./settingsSchema";

const CODE_LABELS: Record<string, string> = { BS8110: "BS 8110", EC2: "EC2 (EN 1992-1-1)" };
const RULE_LABELS: Record<string, string> = {
  "6.10": "Expr. (6.10)",
  "6.10a/b": "Expr. (6.10a/b)",
};
const FY_LABELS: Record<number, string> = {
  250: "250 (mild)",
  410: "410 (high yield)",
  460: "460 (high yield)",
};
const UNIT_LABELS: Record<string, string> = { kN_m_mm: "kN, m, mm" };
const N_MM2 = "N/mm²";
const COVER_FIELDS = [
  ["slab_mm", "Slabs"],
  ["beam_mm", "Beams"],
  ["column_mm", "Columns"],
  ["wall_mm", "Walls"],
  ["foundation_mm", "Foundations"],
] as const;

function words(value: string): string {
  const text = value.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function options<T extends string | number>(values: T[], label: (v: T) => string = String) {
  return values.map((value) => ({ value, label: label(value) }));
}

const stringChoices = (model: string, field: string) => choices(model, field) as string[];
const numberChoices = (model: string, field: string) => choices(model, field) as number[];

export function ProjectSetup({ mode }: { mode: "new" | "edit" }) {
  return mode === "new" ? <NewProject /> : <EditProject />;
}

function NewProject() {
  // The engine's defaults with this computer's choices for new projects (unit 3.5g-3).
  const [settings, setSettings] = useState(() =>
    withAppDefaults(defaultSettings(), useAppSettingsStore.getState().settings),
  );
  const latest = useRef(settings); // Create reads the last committed values
  const [invalid, setInvalid] = useState<ReadonlySet<string>>(new Set());
  const createProject = useProjectStore((s) => s.createProject);
  const busy = useProjectStore((s) => s.busy);
  const setMainView = useLayoutStore((s) => s.setMainView);

  const commit = (update: (s: ProjectSettings) => ProjectSettings): CommitResult => {
    latest.current = update(latest.current);
    setSettings(latest.current);
    return undefined; // local only: nothing for the engine to refuse
  };
  const validity = (field: string, ok: boolean) =>
    setInvalid((prev) => {
      const next = new Set(prev);
      if (ok) next.delete(field);
      else next.add(field);
      return next;
    });

  return (
    <SetupLayout
      title="New project"
      footer={
        <>
          <Button onClick={() => setMainView("canvas")}>Cancel</Button>
          <Button
            variant="primary"
            disabled={busy || invalid.size > 0}
            onClick={() => void createProject(latest.current)}
          >
            Create…
          </Button>
        </>
      }
    >
      <SettingsFields
        settings={settings}
        commit={commit}
        onCodeChange={(code) => commit((s) => ({ ...s, code }))}
        onValidity={validity}
      />
    </SetupLayout>
  );
}

function EditProject() {
  const opened = useProjectStore((s) => s.opened);
  const applySettings = useProjectStore((s) => s.applySettings);
  const toast = useToast();
  const [pendingCode, setPendingCode] = useState<DesignCode | null>(null);
  if (!opened) return null;
  const settings = opened.project.settings;

  const commit = (update: (s: ProjectSettings) => ProjectSettings) =>
    applySettings(update).then((marked) => {
      // The plan draws from the model view: statuses (and unit texts) follow the change.
      if (marked !== null) void useGridsStoreysStore.getState().refresh();
      if (marked) {
        const noun = marked === 1 ? "result" : "results";
        toast({ tone: "info", message: `${marked} ${noun} marked out of date` });
      }
      return marked !== null;
    });

  return (
    <SetupLayout title="Project setup" subtitle={opened.path}>
      <SettingsFields settings={settings} commit={commit} onCodeChange={setPendingCode} />
      <ConfirmCodeChange
        from={settings.code}
        to={pendingCode}
        onCancel={() => setPendingCode(null)}
        onConfirm={(code) => {
          setPendingCode(null);
          void commit((s) => ({ ...s, code }));
        }}
      />
    </SetupLayout>
  );
}

interface SetupLayoutProps {
  title: string;
  subtitle?: string;
  footer?: ReactNode;
  children: ReactNode;
}

function SetupLayout({ title, subtitle, footer, children }: SetupLayoutProps) {
  return (
    <section
      aria-label={title}
      className="flex min-h-0 min-w-0 flex-1 flex-col overflow-y-auto bg-bg p-4 text-text"
    >
      <div className="flex w-full max-w-3xl flex-col gap-4">
        <div>
          <h2 className="text-base font-semibold">{title}</h2>
          {subtitle && <p className="truncate font-mono text-xs text-text-muted">{subtitle}</p>}
        </div>
        {children}
        {footer && <div className="flex justify-end gap-2">{footer}</div>}
      </div>
    </section>
  );
}

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <fieldset className="rounded border border-border bg-surface p-3">
      <legend className="px-1 text-xs font-semibold text-text-muted">{title}</legend>
      <div className="grid grid-cols-[repeat(auto-fill,minmax(12rem,1fr))] gap-3">{children}</div>
    </fieldset>
  );
}

interface SettingsFieldsProps {
  settings: ProjectSettings;
  commit: (update: (s: ProjectSettings) => ProjectSettings) => CommitResult;
  onCodeChange: (code: DesignCode) => void;
  onValidity?: (field: string, ok: boolean) => void;
}

/** Sizes a newly placed element starts with (engine practice defaults, spec 10). */
const SIZE_FIELDS = [
  ["column_b_mm", "Column b"],
  ["column_h_mm", "Column h"],
  ["beam_b_mm", "Beam b"],
  ["beam_h_mm", "Beam h"],
  ["slab_thickness_mm", "Slab thickness"],
  ["wall_thickness_mm", "Wall thickness"],
] as const;

function SettingsFields({ settings, commit, onCodeChange, onValidity }: SettingsFieldsProps) {
  const { bs8110, ec2, covers } = settings;
  const setBs = (patch: Partial<typeof bs8110>) =>
    commit((s) => ({ ...s, bs8110: { ...s.bs8110, ...patch } }));
  const setEc2 = (patch: Partial<typeof ec2>) =>
    commit((s) => ({ ...s, ec2: { ...s.ec2, ...patch } }));
  const validity = (field: string) => (ok: boolean) => onValidity?.(field, ok);

  const number = (
    model: "BS8110Settings" | "EC2Settings" | "Covers",
    field: string,
    label: string,
    unit: string,
    value: number,
    onCommit: (v: number) => CommitResult,
  ) => (
    <CommitNumber
      key={`${model}.${field}`}
      label={label}
      unit={unit}
      value={value}
      {...numberLimits(model, field)}
      onCommit={onCommit}
      onValidity={validity(`${model}.${field}`)}
    />
  );

  return (
    <>
      <Group title="Project">
        {(["name", "client", "engineer"] as const).map((field) => (
          <CommitText
            key={field}
            label={words(field)}
            value={settings[field]}
            maxLength={textMaxLength(field)}
            onCommit={(value) => commit((s) => ({ ...s, [field]: value }))}
          />
        ))}
      </Group>

      <Group title="Design code">
        <DesignCodeFields settings={settings} commit={commit} onCodeChange={onCodeChange} />
      </Group>

      <Group title="Materials">
        {settings.code === "BS8110" ? (
          <>
            {number("BS8110Settings", "fcu_MPa", "Concrete fcu", N_MM2, bs8110.fcu_MPa, (v) =>
              setBs({ fcu_MPa: v }),
            )}
            <CommitSelect
              label="Main steel fy"
              value={bs8110.fy_MPa}
              options={options(
                numberChoices("BS8110Settings", "fy_MPa") as (typeof bs8110.fy_MPa)[],
                (v) => FY_LABELS[v] ?? String(v),
              )}
              onCommit={(fy_MPa) => setBs({ fy_MPa })}
            />
            <CommitSelect
              label="Link steel fyv"
              value={bs8110.fyv_MPa}
              options={options(
                numberChoices("BS8110Settings", "fyv_MPa") as (typeof bs8110.fyv_MPa)[],
                (v) => FY_LABELS[v] ?? String(v),
              )}
              onCommit={(fyv_MPa) => setBs({ fyv_MPa })}
            />
            <CommitSelect
              label="Exposure"
              value={bs8110.exposure}
              options={options(
                stringChoices("BS8110Settings", "exposure") as (typeof bs8110.exposure)[],
                words,
              )}
              onCommit={(exposure) => setBs({ exposure })}
            />
          </>
        ) : (
          <>
            {number("EC2Settings", "fck_MPa", "Concrete fck", N_MM2, ec2.fck_MPa, (v) =>
              setEc2({ fck_MPa: v }),
            )}
            {number("EC2Settings", "fyk_MPa", "Main steel fyk", N_MM2, ec2.fyk_MPa, (v) =>
              setEc2({ fyk_MPa: v }),
            )}
            {number("EC2Settings", "fywk_MPa", "Link steel fywk", N_MM2, ec2.fywk_MPa, (v) =>
              setEc2({ fywk_MPa: v }),
            )}
            {number(
              "EC2Settings",
              "delta_c_dev_mm",
              "Cover deviation Δcdev",
              "mm",
              ec2.delta_c_dev_mm,
              (v) => setEc2({ delta_c_dev_mm: v }),
            )}
            <CommitSelect
              label="Exposure class"
              value={ec2.exposure_class}
              options={options(
                stringChoices("EC2Settings", "exposure_class") as (typeof ec2.exposure_class)[],
              )}
              onCommit={(exposure_class) => setEc2({ exposure_class })}
            />
          </>
        )}
      </Group>

      <Group title="Nominal cover">
        {COVER_FIELDS.map(([field, label]) =>
          number("Covers", field, label, "mm", covers[field], (v) =>
            commit((s) => ({ ...s, covers: { ...s.covers, [field]: v } })),
          ),
        )}
      </Group>

      <Group title="Default sizes for new elements">
        {SIZE_FIELDS.map(([field, label]) => (
          <CommitNumber
            key={field}
            label={label}
            unit="mm"
            value={settings.default_sizes[field]}
            {...sizeLimits(field)}
            onCommit={(v) =>
              commit((s) => ({ ...s, default_sizes: { ...s.default_sizes, [field]: v } }))
            }
            onValidity={validity(`DefaultSizes.${field}`)}
          />
        ))}
      </Group>

      <Group title="Detailing and display">
        <CommitSelect
          label="Bar mark"
          value={settings.bar_mark}
          options={options(
            stringChoices("ProjectSettings", "bar_mark") as (typeof settings.bar_mark)[],
          )}
          onCommit={(bar_mark) => commit((s) => ({ ...s, bar_mark }))}
        />
        <CommitSelect
          label="Display units"
          value={settings.display_units}
          options={[
            {
              value: settings.display_units,
              label: UNIT_LABELS[settings.display_units] ?? settings.display_units,
            },
          ]}
          onCommit={() => undefined}
          disabled
        />
        <CommitSelect
          label="Length unit (grids, storey heights)"
          value={settings.length_unit}
          options={(
            stringChoices("ProjectSettings", "length_unit") as (typeof settings.length_unit)[]
          ).map((value) => ({ value, label: value }))}
          onCommit={(length_unit) => commit((s) => ({ ...s, length_unit }))}
        />
        <Checkbox
          label="Skip I and O in suggested grid labels"
          className="self-end pb-2"
          checked={settings.skip_io_labels}
          onChange={(event) => {
            const skip_io_labels = event.target.checked;
            void commit((s) => ({ ...s, skip_io_labels }));
          }}
        />
      </Group>
    </>
  );
}

/** Design code with its edition, or National Annex and load combination (shared with the
 * Settings window, unit 3.5g-3). A code change goes through `onCodeChange` (a warning first
 * for an open project). */
export function DesignCodeFields({
  settings,
  commit,
  onCodeChange,
}: {
  settings: ProjectSettings;
  commit: (update: (s: ProjectSettings) => ProjectSettings) => CommitResult;
  onCodeChange: (code: DesignCode) => void;
}) {
  const { bs8110, ec2 } = settings;
  const setBs = (patch: Partial<typeof bs8110>) =>
    commit((s) => ({ ...s, bs8110: { ...s.bs8110, ...patch } }));
  const setEc2 = (patch: Partial<typeof ec2>) =>
    commit((s) => ({ ...s, ec2: { ...s.ec2, ...patch } }));
  return (
    <>
      <CommitSelect
        label="Design code"
        value={settings.code}
        options={options(
          stringChoices("ProjectSettings", "code") as DesignCode[],
          (v) => CODE_LABELS[v] ?? v,
        )}
        onCommit={onCodeChange}
      />
      {settings.code === "BS8110" ? (
        <CommitSelect
          label="BS 8110 edition"
          value={bs8110.edition}
          options={options(stringChoices("BS8110Settings", "edition") as (typeof bs8110.edition)[])}
          onCommit={(edition) => setBs({ edition })}
        />
      ) : (
        <>
          <CommitSelect
            label="National Annex"
            value={ec2.national_annex}
            options={options(
              stringChoices("EC2Settings", "national_annex") as (typeof ec2.national_annex)[],
            )}
            onCommit={(national_annex) => setEc2({ national_annex })}
          />
          <CommitSelect
            label="Load combination (EN 1990)"
            value={ec2.combination_rule}
            options={options(
              stringChoices("EC2Settings", "combination_rule") as (typeof ec2.combination_rule)[],
              (v) => RULE_LABELS[v] ?? v,
            )}
            onCommit={(combination_rule) => setEc2({ combination_rule })}
          />
        </>
      )}
    </>
  );
}

/** "Change design code?": every result becomes out of date. */
export function ConfirmCodeChange({
  from,
  to,
  onCancel,
  onConfirm,
}: {
  from: DesignCode;
  to: DesignCode | null;
  onCancel: () => void;
  onConfirm: (code: DesignCode) => void;
}) {
  return (
    <Modal
      open={to !== null}
      onOpenChange={(open) => !open && onCancel()}
      title="Change design code?"
      description={`Change the design code from ${CODE_LABELS[from] ?? from} to ${
        to ? (CODE_LABELS[to] ?? to) : ""
      }? All results will be marked out of date.`}
      footer={
        <>
          <Button onClick={onCancel}>Cancel</Button>
          <Button variant="primary" onClick={() => to && onConfirm(to)}>
            Change code
          </Button>
        </>
      }
    />
  );
}
