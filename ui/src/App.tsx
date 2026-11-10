import { lazy, Suspense, useSyncExternalStore } from "react";
import { focusRing } from "./components/styles";
import { EngineStatus } from "./features/engine/EngineStatus";

// Dev builds only: Vite replaces import.meta.env.DEV with false in production,
// so the page and its import are dropped from the bundle.
const ComponentsPage = import.meta.env.DEV
  ? lazy(() => import("./features/dev/ComponentsPage").then((m) => ({ default: m.ComponentsPage })))
  : null;

const DEV_COMPONENTS_HASH = "#/dev/components";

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

  return (
    <main className="min-h-screen bg-bg p-4 font-sans text-text">
      <p>Structure App</p>
      <EngineStatus />
      {/* Temporary: remove in spec 01 step 3 (the shell replaces this screen). */}
      {import.meta.env.DEV && (
        <a href={DEV_COMPONENTS_HASH} className={`text-sm text-accent underline ${focusRing}`}>
          Components
        </a>
      )}
    </main>
  );
}
