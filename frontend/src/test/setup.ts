import { configure } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { afterEach } from "vitest";
import { cleanup } from "@testing-library/react";

// Visitors of the tests read French, as the texts written in the code.
Object.defineProperty(navigator, "languages", { value: ["fr-FR"], configurable: true });

// jsdom does not open dialogs.
HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
  this.open = true;
};
HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) {
  this.open = false;
};

afterEach(() => {
  cleanup();
  localStorage.clear();
  delete document.documentElement.dataset.theme;
});

// The pages are downloaded when they open: one second is short on a busy computer.
configure({ asyncUtilTimeout: 5000 });
