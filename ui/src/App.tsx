import { lazy, Suspense, useSyncExternalStore } from "react";
import { AppShell } from "./features/shell/AppShell";

// Dev builds only: Vite replaces import.meta.env.DEV with false in production,
// so the page and its import are dropped from the bundle.
const ComponentsPage = import.meta.env.DEV
  ? lazy(() => import("./features/dev/ComponentsPage").then((m) => ({ default: m.ComponentsPage })))
  : null;

const CanvasPerfPage = import.meta.env.DEV
  ? lazy(() => import("./features/dev/CanvasPerfPage").then((m) => ({ default: m.CanvasPerfPage })))
  : null;

const View3dPerfPage = import.meta.env.DEV
  ? lazy(() => import("./features/dev/View3dPerfPage").then((m) => ({ default: m.View3dPerfPage })))
  : null;
const DEV_COMPONENTS_HASH = "#/dev/components";
const DEV_CANVAS_PERF_HASH = "#/dev/canvas-perf";
const DEV_VIEW3D_PERF_HASH = "#/dev/view3d-perf";

function subscribeHash(onChange: () => void): () => void {
  window.addEventListener("hashchange", onChange);
  return () => window.removeEventListener("hashchange", onChange);
}

function useHash(): string {
  return useSyncExternalStore(subscribeHash, () => window.location.hash);
}

export function App() {
  const hash = useHash();

  if (ComponentsPage && hash === DEV_COMPONENTS_HASH) {
    return (
      <Suspense fallback={null}>
        <ComponentsPage />
      </Suspense>
    );
  }

  if (CanvasPerfPage && hash === DEV_CANVAS_PERF_HASH) {
    return (
      <Suspense fallback={null}>
        <CanvasPerfPage />
      </Suspense>
    );
  }

  if (View3dPerfPage && hash === DEV_VIEW3D_PERF_HASH) {
    return (
      <Suspense fallback={null}>
        <View3dPerfPage />
      </Suspense>
    );
  }

  return <AppShell />;
}
