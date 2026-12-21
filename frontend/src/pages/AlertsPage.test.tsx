import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { mockApi, renderPage } from "../test/utils";
import { AlertsPage } from "./AlertsPage";

afterEach(() => vi.unstubAllGlobals());

const SETTINGS = {
  email_alerts_enabled: false,
  alert_min_score: 70,
  alert_frequency: "after_search",
  auto_search_enabled: false,
  auto_search_weekday: "daily",
  auto_search_hour: 8,
  auto_search_provider: "all",
  auto_search_depth: "standard",
  auto_search_daily_limit: 10,
  followup_emails_enabled: false,
};

it("saves the auto-search schedule with the hour converted to UTC", async () => {
  vi.spyOn(Date.prototype, "getTimezoneOffset").mockReturnValue(-60); // UTC+1
  const fetchMock = mockApi({
    "/api/me/notifications": (init?: RequestInit) =>
      init?.method === "PUT" ? JSON.parse(init.body as string) : SETTINGS,
    "/api/meta/analysis": {
      providers: [{ value: "all", label: "Tous" }],
      depths: [{ value: "standard", label: "Standard", offers: 60 }],
      default_provider: "all",
      default_depth: "standard",
    },
  });
  renderPage(<AlertsPage />);

  await userEvent.click(await screen.findByLabelText("Activer la recherche automatique"));
  expect(screen.getByLabelText("Heure (heure locale)")).toHaveValue("9");
  await userEvent.selectOptions(screen.getByLabelText("Jour"), "monday");
  await userEvent.selectOptions(screen.getByLabelText("Heure (heure locale)"), "7");
  await userEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

  expect(await screen.findByText("Préférences enregistrées.")).toBeInTheDocument();
  const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT");
  expect(JSON.parse(put![1]!.body as string)).toMatchObject({
    auto_search_enabled: true,
    auto_search_weekday: "monday",
    auto_search_hour: 6,
  });
});
