import { useEffect, useState } from "react";

/** Changes each time web fonts finish loading. A row fitted to its width (tab bar, ribbon)
 * includes it in its fit key: at a cold start the row can be measured with the wider
 * fallback font, and the fold must be redone once Inter has loaded (founder bug, 2026-11-21:
 * Drawings and Reports folded into More with free space left). */
export function useFontsVersion(): number {
  const [version, setVersion] = useState(0);
  useEffect(() => {
    const fonts = document.fonts as FontFaceSet | undefined; // jsdom has none
    if (!fonts) return;
    let live = true;
    const bump = () => live && setVersion((v) => v + 1);
    fonts.addEventListener("loadingdone", bump);
    void fonts.ready.then(bump);
    return () => {
      live = false;
      fonts.removeEventListener("loadingdone", bump);
    };
  }, []);
  return version;
}
