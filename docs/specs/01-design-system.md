# 01 – Design System and App Shell

> Build units: 0.5 · Depends on: 00

## 1. Goal
Give the app one consistent, serious engineering look before any features are built: tokens, typography, base components and the main layout shell (top bar, sidebar, canvas area, calc panel, status bar), in both light and dark mode.

## 2. Design
- Tokens and status colours exactly as in `ui-context.md` §2. Teal is the only accent.
- Fonts: Inter (UI), JetBrains Mono (numbers and formulas), with tabular figures.
- Status always uses **colour + icon + label**: ✓ Pass · ✗ Fail · ⟳ Out of date · – Not designed · ✗ hatched for Override fail.
- Shell layout as in `ui-context.md` §3:
  - Top bar: project name, code badge, storey picker, action buttons (disabled placeholders for now)
  - Sidebar: collapsible to icons only. Sections: Project, Grids & Storeys, Elements, Loads, Soils, Results, Drawings, Reports.
  - Canvas area: fills the remaining space
  - Right calc panel: resizable (280–640 px), collapsible
  - Status bar: errors · out of date · fails · autosave state
- Base components: Button (primary, secondary, ghost, danger), IconButton, Input (with unit suffix), NumberInput, Select, Checkbox, Tabs, Modal, Tooltip, Toast, StatusBadge, Panel, Table, Drawer.

## 3. Implementation

### Step 1: Tokens and theme
```
Implement design tokens from ui-context.md §2 as CSS variables for light and dark,
mapped into tailwind.config (no raw hex in components).
Add a ThemeProvider with light (default) / dark / system, persisted to local
settings. Add Inter + JetBrains Mono locally (no CDN; app is offline).
```

### Step 2: Base components
```
Build the base components listed in spec 01 §2 under /ui/src/components.
NumberInput must show a unit suffix (e.g. "mm", "kN/m²"), reject non-numeric input,
and support min/max. StatusBadge renders icon + label + colour for the 5 statuses.
Write Vitest + Testing Library tests for NumberInput and StatusBadge.
Add a /dev/components route (dev builds only) showing every component in both themes.
```

### Step 3: App shell layout
```
Build the shell: TopBar, Sidebar (collapsible, remembers state), CanvasArea
(placeholder), CalcPanel (resizable 280–640 px, collapsible), StatusBar,
BottomDrawer (for error list later). Keyboard: Ctrl+B toggles sidebar,
Ctrl+J toggles calc panel. Action buttons exist but are disabled.
```

## 4. Dependencies
- Specs: 00
- Libraries: Tailwind, lucide-react (icons), Radix UI primitives (optional, for accessible modal, tooltip and tabs), Zustand (UI state)

## 5. Scope limits
- No real canvas drawing (spec 09)
- No engineering data
- No new colours beyond the tokens. Status colours are used for status only.

## 6. Check when done
- [ ] Light and dark mode both look correct on every component on the dev page
- [ ] No raw hex colours in component files (search the code)
- [ ] Status is readable in greyscale (icon + label present)
- [ ] Sidebar and calc panel collapse and resize, and remember their state after restart
- [ ] Fonts load offline (test with Wi-Fi off)
- [ ] progress-tracker.md updated for unit 0.5
