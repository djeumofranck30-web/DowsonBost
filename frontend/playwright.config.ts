import { defineConfig } from "@playwright/test";

// Another port for each run made at the same time.
const PORT = Number(process.env.E2E_PORT ?? 4180);
export const MAILS_DIR = `test-results-mails/${PORT}`;

// Whole journeys in a real browser, on the real server: see e2e/server.py.
//   npm run build && npm run e2e
export default defineConfig({
  testDir: "e2e",
  fullyParallel: false,
  workers: 1, // one site, one database
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://localhost:${PORT}`,
    locale: "fr-FR",
    timezoneId: "Europe/Paris",
    viewport: { width: 1280, height: 900 },
    actionTimeout: 10_000,
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
  webServer: {
    command: `${process.env.PYTHON ?? "python"} e2e/server.py`,
    url: `http://localhost:${PORT}/connexion`,
    env: { PORT: String(PORT), MAILS_DIR },
    timeout: 90_000,
  },
});
