import "@testing-library/jest-dom/vitest";
import { afterEach } from "vitest";
import { cleanup } from "@testing-library/react";

// Visitors of the tests read French, as the texts written in the code.
Object.defineProperty(navigator, "languages", { value: ["fr-FR"], configurable: true });

afterEach(() => {
  cleanup();
  localStorage.clear();
});
