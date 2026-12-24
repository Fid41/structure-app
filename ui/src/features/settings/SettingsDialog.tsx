// Settings window (unit 3.5g-3, like Revit's File → Options): File → Settings…, Ctrl+, or the
// gear in the title bar. "This computer": app settings, saved at once in the app settings
// file. "This project" (only while one is open): saved in the project through the engine's
// /project/settings, autosaved and undoable (Ctrl+Z); the length unit only changes how
// lengths are entered and shown (stored mm never change). Autosave is always on.
import { useGridsStoreysStore } from "../grids-storeys/gridsStoreysStore";
import { useState } from "react";
import { NumberInput } from "../../components/NumberInput";
import { Checkbox } from "../../components/Checkbox";
import { Modal } from "../../components/Modal";
import { Select } from "../../components/Select";
import { useToast } from "../../components/toastContext";
import { useTheme } from "../../theme/useTheme";
import type { ThemeMode } from "../../theme/themeStorage";
import { CommitNumber, CommitSelect } from "../project/CommitFields";
import { ConfirmCodeChange, DesignCodeFields } from "../project/ProjectSetup";
import { useProjectStore } from "../project/projectStore";
import {
  choices,
  numberLimits,
  type DesignCode,
  type ProjectSettings,
} from "../project/settingsSchema";
import { useAppSettingsStore } from "./appSettings";
import { BeamDetailingFields } from "./BeamDetailingFields";
import { ColumnDetailingFields } from "./ColumnDetailingFields";
import { FoundationDetailingFields } from "./FoundationDetailingFields";
import { SlabDetailingFields } from "./SlabDetailingFields";

const THEMES: { value: ThemeMode; label: string }[] = [
  { value: "light", label: "Light" },
  { value: "dark", label: "Dark" },
  { value: "system", label: "Follow Windows theme" },
];
const CODES: { value: DesignCode; label: string }[] = [
  { value: "BS8110", label: "BS 8110" },
  { value: "EC2", label: "EC2 (EN 1992-1-1)" },
];
const UNITS = [
  { value: "mm", label: "mm" },
  { value: "m", label: "m" },
];

export function SettingsDialog() {
  const open = useAppSettingsStore((s) => s.open);
  const setOpen = useAppSettingsStore((s) => s.setOpen);
  const projectOpen = useProjectStore((s) => s.opened !== null);
  return (
    <Modal open={open} onOpenChange={setOpen} title="Settings">
      <div className="flex flex-col gap-5 text-sm">
        <AppSection />
        {projectOpen ? (
          <ProjectSection />
        ) : (
          <p className="text-xs text-text-muted">Open a project to change its settings.</p>
        )}
        <p className="text-xs text-text-muted">Autosave is always on.</p>
      </div>
    </Modal>
  );
}

function Section({
  title,
  note,
  children,
}: {
  title: string;
  note: string;
  children: React.ReactNode;
}) {
  return (
    <section aria-label={title} className="flex flex-col gap-3">
      <header>
        <h3 className="font-semibold">{title}</h3>
        <p className="text-xs text-text-muted">{note}</p>
      </header>
      <div className="grid grid-cols-2 gap-3">{children}</div>
    </section>
  );
}

function AppSection() {
  const { mode, setMode } = useTheme();
  const settings = useAppSettingsStore((s) => s.settings);
  const update = useAppSettingsStore((s) => s.update);
  const code = settings.default_code;
  const editions = (
    code === "BS8110"
      ? choices("BS8110Settings", "edition")
      : choices("EC2Settings", "national_annex")
  ) as string[];
  const edition = settings.default_edition[code] ?? "";
  return (
    <Section title="This computer" note="Saved on this computer, not in the project.">
      <Select
        label="Theme"
        value={mode}
        options={THEMES}
        onChange={(e) => setMode(e.target.value as ThemeMode)}
      />
      <Select
        label="Length unit for new projects"
        value={settings.default_length_unit}
        options={UNITS}
        onChange={(e) => update({ default_length_unit: e.target.value === "m" ? "m" : "mm" })}
      />
      <Select
        label="Design code for new projects"
        value={code}
        options={CODES}
        onChange={(e) => update({ default_code: e.target.value === "EC2" ? "EC2" : "BS8110" })}
      />
      <Select
        label={
          code === "BS8110" ? "BS 8110 edition for new projects" : "National Annex for new projects"
        }
        value={edition}
        options={[
          { value: "", label: "Engine default" },
          ...editions.map((e) => ({ value: e, label: e })),
        ]}
        onChange={(e) => {
          // "Engine default" removes this code's entry; another code's choice is kept.
          const next = Object.fromEntries(
            Object.entries(settings.default_edition).filter(([c]) => c !== code),
          );
          if (e.target.value !== "") next[code] = e.target.value;
          update({ default_edition: next });
        }}
      />
      <Checkbox
        label="Show the Start screen on launch (off: reopen the last project)"
        className="col-span-2"
        checked={settings.show_start_screen}
        onChange={(e) => update({ show_start_screen: e.target.checked })}
      />
    </Section>
  );
}

function ProjectSection() {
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
    <Section
      title="This project"
      note={`Saved in ${opened.project.settings.name || "the project"}; undo with Ctrl+Z.`}
    >
      <CommitSelect
        label="Length unit (grids, storey heights)"
        value={settings.length_unit}
        options={(
          choices("ProjectSettings", "length_unit") as ProjectSettings["length_unit"][]
        ).map((value) => ({ value, label: value }))}
        onCommit={(length_unit) => commit((s) => ({ ...s, length_unit }))}
      />
      <DesignCodeFields settings={settings} commit={commit} onCodeChange={setPendingCode} />
      <UnitWeightField
        value={settings.concrete_unit_weight_kN_per_m3 ?? null}
        onCommit={(unit_weight) =>
          commit((s) => ({ ...s, concrete_unit_weight_kN_per_m3: unit_weight }))
        }
      />
      <Checkbox
        label="Reduce imposed floor load by the number of floors carried (columns, walls, foundations)"
        className="col-span-2"
        checked={settings.imposed_load_reduction}
        onChange={(e) => {
          const on = e.target.checked;
          void commit((s) => ({ ...s, imposed_load_reduction: on }));
        }}
      />
      <BeamDetailingFields
        value={settings.beam_detailing}
        bar_mark={settings.bar_mark}
        onCommit={(beam_detailing) => commit((s) => ({ ...s, beam_detailing }))}
      />
      <SlabDetailingFields
        value={settings.slab_detailing}
        bar_mark={settings.bar_mark}
        onCommit={(slab_detailing) => commit((s) => ({ ...s, slab_detailing }))}
      />
      <ColumnDetailingFields
        value={settings.column_detailing}
        bar_mark={settings.bar_mark}
        ec2={settings.code === "EC2"}
        onCommit={(column_detailing) => commit((s) => ({ ...s, column_detailing }))}
      />
      <FoundationDetailingFields
        value={settings.foundation_detailing}
        bar_mark={settings.bar_mark}
        onCommit={(foundation_detailing) => commit((s) => ({ ...s, foundation_detailing }))}
      />
      <CommitNumber
        label="Bar schedule wastage (mass totals only)"
        unit="%"
        value={settings.bbs_wastage_percent}
        {...numberLimits("ProjectSettings", "bbs_wastage_percent")}
        onCommit={(bbs_wastage_percent) => commit((s) => ({ ...s, bbs_wastage_percent }))}
      />
      <ConfirmCodeChange
        from={settings.code}
        to={pendingCode}
        onCancel={() => setPendingCode(null)}
        onConfirm={(code) => {
          setPendingCode(null);
          void commit((s) => ({ ...s, code }));
        }}
      />
    </Section>
  );
}

/** The concrete unit weight for self-weight (spec 14): empty = the design code's default.
 * Sent on blur or Enter; a refused value shows the saved one again. */
function UnitWeightField({
  value,
  onCommit,
}: {
  value: number | null;
  onCommit: (value: number | null) => Promise<boolean>;
}) {
  const [entry, setEntry] = useState<number | null>(value);
  const [shown, setShown] = useState(value);
  if (shown !== value) {
    setShown(value);
    setEntry(value);
  }
  const commit = () => {
    if (entry === value) return;
    void onCommit(entry).then((ok) => {
      if (!ok) setEntry(value);
    });
  };
  return (
    <NumberInput
      label="Concrete unit weight (empty: design code default)"
      unit="kN/m³"
      value={entry}
      placeholder="Code default"
      onChange={setEntry}
      onBlur={commit}
      onKeyDown={(event) => {
        if (event.key === "Enter") commit();
      }}
    />
  );
}
