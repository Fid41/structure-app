import { Plus, Settings, Trash2 } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Button, type ButtonVariant } from "../../components/Button";
import { Checkbox } from "../../components/Checkbox";
import { Drawer } from "../../components/Drawer";
import { IconButton } from "../../components/IconButton";
import { Input } from "../../components/Input";
import { Modal } from "../../components/Modal";
import { NumberInput } from "../../components/NumberInput";
import { Panel } from "../../components/Panel";
import { Select } from "../../components/Select";
import { StatusBadge } from "../../components/StatusBadge";
import { Table } from "../../components/Table";
import { Tabs } from "../../components/Tabs";
import { Tooltip } from "../../components/Tooltip";
import { useToast } from "../../components/toastContext";
import { ELEMENT_STATUSES, type ElementStatus } from "../../components/status";
import type { ResolvedTheme, ThemeMode } from "../../theme/themeStorage";
import { useTheme } from "../../theme/useTheme";
import { CalcPanel } from "../calc-panel/CalcPanel";
import { SAMPLE_ANALYSIS } from "../calc-panel/sampleAnalysis";
import { SAMPLE_RESULT, SAMPLE_SECTIONS } from "../calc-panel/sampleResult";

// Placeholder rows to show the layout only; not engineering data.
interface DemoRow {
  id: string;
  sizeMm: string;
  status: ElementStatus;
}
const DEMO_ROWS: DemoRow[] = [
  { id: "B1", sizeMm: "300 × 600", status: "pass" },
  { id: "B2", sizeMm: "250 × 450", status: "fail" },
  { id: "C1", sizeMm: "400 × 400", status: "out_of_date" },
];

const THEMES: ResolvedTheme[] = ["light", "dark"];
const BUTTON_VARIANTS: ButtonVariant[] = ["primary", "secondary", "ghost", "danger"];

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <h2 className="text-xs font-semibold tracking-wide text-text-muted uppercase">{title}</h2>
      <div className="flex flex-wrap items-end gap-3">{children}</div>
    </section>
  );
}

function Showcase({ theme }: { theme: ResolvedTheme }) {
  const [spanMm, setSpanMm] = useState<number | null>(6000);
  const [loadKnPerM2, setLoadKnPerM2] = useState<number | null>(1.5);
  const [code, setCode] = useState("bs8110");
  const [braced, setBraced] = useState(true);
  const [modalOpen, setModalOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(true);
  const toast = useToast();

  return (
    <div
      data-theme={theme}
      data-testid={`showcase-${theme}`}
      className="flex flex-1 flex-col gap-6 rounded border border-border bg-bg p-4 text-text"
    >
      <h1 className="text-sm font-semibold">Theme: {theme}</h1>

      <Section title="Button">
        <Button variant="primary">Primary</Button>
        <Button variant="secondary">Secondary</Button>
        <Button variant="ghost">Ghost</Button>
        <Button variant="danger">Danger</Button>
      </Section>

      <Section title="Button (disabled)">
        {BUTTON_VARIANTS.map((variant) => (
          <Button key={variant} variant={variant} disabled>
            {`${variant.charAt(0).toUpperCase()}${variant.slice(1)} disabled`}
          </Button>
        ))}
      </Section>

      <Section title="IconButton">
        <IconButton icon={Plus} label="Add" />
        <IconButton icon={Settings} label="Settings" />
        <IconButton icon={Trash2} label="Delete" disabled />
      </Section>

      <Section title="Input">
        <Input label="Project name" defaultValue="Office block" />
        <Input label="Cover" unit="mm" defaultValue="25" />
        <Input label="Reference" error="Required" />
        <Input label="Disabled input" unit="mm" defaultValue="25" disabled />
      </Section>

      <Section title="NumberInput">
        <NumberInput label="Span" unit="mm" min={0} value={spanMm} onChange={setSpanMm} />
        <NumberInput
          label="Imposed load"
          unit="kN/m²"
          min={0}
          max={10}
          value={loadKnPerM2}
          onChange={setLoadKnPerM2}
        />
        <NumberInput label="Out of range" unit="mm" min={100} value={50} onChange={() => {}} />
        <NumberInput label="Disabled" unit="mm" value={300} onChange={() => {}} disabled />
      </Section>

      <Section title="Select">
        <Select
          label="Design code"
          value={code}
          onChange={(event) => setCode(event.target.value)}
          options={[
            { value: "bs8110", label: "BS 8110" },
            { value: "ec2", label: "Eurocode 2" },
          ]}
        />
        <Select
          label="Disabled select"
          value="bs8110"
          onChange={() => {}}
          disabled
          options={[{ value: "bs8110", label: "BS 8110" }]}
        />
      </Section>

      <Section title="Checkbox">
        <Checkbox
          label="Braced structure"
          checked={braced}
          onChange={(e) => setBraced(e.target.checked)}
        />
        <Checkbox label="Disabled" disabled />
      </Section>

      <Section title="StatusBadge">
        {ELEMENT_STATUSES.map((status) => (
          <StatusBadge key={status} status={status} />
        ))}
      </Section>

      <Section title="StatusBadge (greyscale)">
        <div data-testid="badges-greyscale" className="flex flex-wrap gap-2 grayscale">
          {ELEMENT_STATUSES.map((status) => (
            <StatusBadge key={status} status={status} />
          ))}
        </div>
      </Section>

      <Section title="Typography">
        <p className="text-sm">IBM Plex Sans — The quick brown fox 0123456789</p>
        <p className="font-mono text-sm">IBM Plex Mono — K = M / (b d² fcu) 0123456789</p>
      </Section>

      <Section title="Panel">
        <Panel title="Properties" actions={<IconButton icon={Settings} label="Panel settings" />}>
          Panel body text
        </Panel>
      </Section>

      <Section title="Table">
        <Table
          caption="Demo elements"
          rowKey={(row) => row.id}
          rows={DEMO_ROWS}
          columns={[
            { key: "id", header: "Element", render: (row) => row.id },
            { key: "size", header: "Size (mm)", render: (row) => row.sizeMm, numeric: true },
            {
              key: "status",
              header: "Status",
              render: (row) => <StatusBadge status={row.status} />,
            },
          ]}
        />
        <Table
          caption="Empty table"
          rowKey={() => ""}
          rows={[]}
          columns={[{ key: "a", header: "Element", render: () => null }]}
          emptyMessage="No elements yet"
        />
      </Section>

      <Section title="Tabs">
        <Tabs
          label="Calc groups"
          items={[
            { value: "flexure", label: "Flexure", content: "Flexure tab content" },
            { value: "shear", label: "Shear", content: "Shear tab content" },
            { value: "deflection", label: "Deflection", content: "Deflection tab content" },
          ]}
        />
      </Section>

      <Section title="Overlays (follow the page theme switch above)">
        <Tooltip content="Tooltip text">
          <Button>Hover for tooltip</Button>
        </Tooltip>
        <Button onClick={() => setModalOpen(true)}>Open modal</Button>
        <Button onClick={() => toast({ tone: "info", message: "Project autosaved" })}>
          Info toast
        </Button>
        <Button onClick={() => toast({ tone: "error", message: "Engine not responding" })}>
          Error toast
        </Button>
        <Modal
          open={modalOpen}
          onOpenChange={setModalOpen}
          title="Delete storey?"
          description="This removes the storey and its elements. You can undo it."
          footer={
            <>
              <Button onClick={() => setModalOpen(false)}>Cancel</Button>
              <Button variant="danger" onClick={() => setModalOpen(false)}>
                Delete
              </Button>
            </>
          }
        />
      </Section>

      <Section title="Drawer">
        {drawerOpen ? (
          <div className="w-full">
            <Drawer title="Errors" open onClose={() => setDrawerOpen(false)}>
              Drawer content (validation errors later)
            </Drawer>
          </div>
        ) : (
          <Button onClick={() => setDrawerOpen(true)}>Reopen drawer</Button>
        )}
      </Section>

      <Section title="Calc panel">
        <div className="w-full max-w-md rounded border border-border bg-surface p-3">
          <CalcPanel
            elementId="B1"
            codeLabel="BS 8110"
            result={SAMPLE_RESULT}
            sections={SAMPLE_SECTIONS}
            analysis={SAMPLE_ANALYSIS}
            onSuggestion={(s) =>
              toast({
                tone: "info",
                message: `Suggestion: ${s.field} → ${String(s.proposed_value)}`,
              })
            }
          />
        </div>
      </Section>
    </div>
  );
}

/** Dev-only page (`#/dev/components`) showing every base component in both themes. */
export function ComponentsPage() {
  const { mode, setMode } = useTheme();
  return (
    <main className="flex min-h-screen flex-col gap-4 bg-bg p-4 font-sans text-text">
      <Select
        label="Page theme (overlays and app)"
        className="w-56"
        value={mode}
        onChange={(event) => setMode(event.target.value as ThemeMode)}
        options={[
          { value: "light", label: "Light" },
          { value: "dark", label: "Dark" },
          { value: "system", label: "System" },
        ]}
      />
      <div className="flex flex-col gap-4 lg:flex-row">
        {THEMES.map((theme) => (
          <Showcase key={theme} theme={theme} />
        ))}
      </div>
    </main>
  );
}
