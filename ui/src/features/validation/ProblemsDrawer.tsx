// The bottom drawer (spec 12 step 2): Model check (the engine's validation issues) and
// Messages (the app's errors, never shown as pop-ups).
import { Drawer } from "../../components/Drawer";
import { Tabs } from "../../components/Tabs";
import { ErrorsPanel } from "../errors/ErrorsPanel";
import { useErrorStore } from "../errors/errorStore";
import { useLayoutStore, type DrawerTab } from "../shell/layoutStore";
import { ModelCheckPanel } from "./ModelCheckPanel";
import { useValidationStore } from "./validationStore";

export function ProblemsDrawer() {
  const open = useLayoutStore((s) => s.bottomDrawerOpen);
  const setOpen = useLayoutStore((s) => s.setBottomDrawerOpen);
  const tab = useLayoutStore((s) => s.drawerTab);
  const setTab = useLayoutStore((s) => s.setDrawerTab);
  const issues = useValidationStore((s) => s.report?.issues.length ?? 0);
  const messages = useErrorStore((s) => s.errors.length);
  return (
    <div className={open ? "h-48 [&>section]:h-full" : undefined}>
      <Drawer open={open} onClose={() => setOpen(false)} title="Problems">
        <Tabs
          label="Problems"
          value={tab}
          onValueChange={(value) => setTab(value as DrawerTab)}
          items={[
            {
              value: "check",
              label: `Model check (${String(issues)})`,
              content: <ModelCheckPanel />,
            },
            {
              value: "messages",
              label: `Messages (${String(messages)})`,
              content: <ErrorsPanel />,
            },
          ]}
        />
      </Drawer>
    </div>
  );
}
