/// <reference types="@testing-library/jest-dom/vitest" />
import * as matchers from "@testing-library/jest-dom/matchers";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, expect, vi } from "vitest";
import { installMatchMedia } from "./matchMedia";

// jsdom cannot draw on a canvas; Konva nodes render as inspectable <div>s (konvaMock.tsx).
vi.mock("react-konva", () => import("./konvaMock"));

// Register jest-dom on the same `expect` the test files import. Do not use the
// "@testing-library/jest-dom/vitest" side-effect entry: it imports vitest natively from
// node_modules, and on Windows a lowercase drive letter in the working directory
// ("c:\..." as VS Code terminals start) makes that a second vitest instance, so the
// matchers land on the wrong `expect` ("Invalid Chai property: toBeInTheDocument").
expect.extend(matchers);

beforeEach(() => {
  installMatchMedia(false);
});

afterEach(() => {
  cleanup();
  window.localStorage.clear();
  delete document.documentElement.dataset.theme;
});
