import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { setToken } from "../api/client";
import { EMPTY_OFFER } from "../api/company";
import { AuthProvider } from "../auth/AuthContext";
import { mockApi, renderPage } from "../test/utils";

const company = { id: 12, name: "Atelier Nova", sector: "", size: "", city: "Lyon", country: "France", website: "", description: "", logo: "" };
const ours = { ...EMPTY_OFFER, id: 3, title: "Menuisier en alternance", city: "Lyon", published_at: "2026-12-20T10:00:00Z", company };
const elsewhere = { title: "Apprenti cuisinier", company: "Colisée", location: "Bordeaux, France", url: "https://jobs.test/9", source: "Site carrière entreprise", published_at: "2026-12-18T09:00:00Z" };

afterEach(() => {
  setToken(null);
  vi.unstubAllGlobals();
});

it("shows both kinds of offers, and searches them", async () => {
  setToken("token");
  const fetchMock = mockApi({
    "/api/users/me": { id: 1, full_name: "Jane Doe", account_type: "candidate", onboarded: true },
    "/api/me/saved-offers": { offers: [] },
    "/api/apprenticeships": { offers: [ours, elsewhere], total: 2, page_size: 20 },
  });
  renderPage(
    <AuthProvider>
      <App />
    </AuthProvider>,
    "/alternance",
  );
  expect(await screen.findByRole("link", { name: "Voir l'offre : Menuisier en alternance" })).toHaveAttribute("href", expect.stringMatching(/^\/emplois\/3/));
  const link = screen.getByRole("link", { name: /^Voir sur le site d'origine : Apprenti cuisinier/ });
  expect(link).toHaveAttribute("href", "https://jobs.test/9");
  expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));
  expect(screen.getByRole("link", { name: "Alternance" })).toHaveAttribute("aria-current", "page");

  const search = () => new URLSearchParams(fetchMock.mock.calls.filter(([url]) => url.startsWith("/api/apprenticeships?")).at(-1)![0].split("?")[1]);
  await userEvent.type(screen.getByLabelText("Ville ou région"), "lyon");
  await waitFor(() => expect(search().get("place")).toBe("lyon"));
  await userEvent.click(screen.getByRole("button", { name: "Effacer les filtres" }));
  await waitFor(() => expect(search().toString()).toBe("page=1"));
});
