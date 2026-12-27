import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { mockApi, renderPage } from "../test/utils";
import { CompanyWeek } from "./CompanyWeek";

afterEach(() => vi.unstubAllGlobals());

const task = { count: 2, offer_id: 4, title: "Vendeur", days: 0 };

it("lists what waits for the company, each with its page, and stops the e-mail of Monday", async () => {
  const mock = mockApi({
    "/api/company/week": {
      tasks: [{ ...task, kind: "waiting", days: 5 }, { ...task, kind: "messages", offer_id: null, title: "" }, { ...task, kind: "restart", offer_id: 6, count: 0 }],
      summary: true, email: true,
    },
  });
  renderPage(<CompanyWeek />);
  expect(await screen.findByText("Candidatures sans réponse : 2, la plus ancienne depuis 5 j")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Répondre : Vendeur" })).toHaveAttribute("href", "/offres/4");
  expect(screen.getByRole("link", { name: "Lire" })).toHaveAttribute("href", "/messages");
  expect(screen.getByRole("link", { name: "Reprendre l'offre : Vendeur" })).toHaveAttribute("href", "/offres/6/modifier");
  await userEvent.click(screen.getByRole("checkbox"));
  await waitFor(() => expect(mock.mock.calls.some(([, init]) => init?.method === "PUT" && init.body === '{"summary":false}')).toBe(true));
});

it("says when nothing waits", async () => {
  mockApi({ "/api/company/week": { tasks: [], summary: false, email: false } });
  renderPage(<CompanyWeek />);
  expect(await screen.findByText("Rien ne vous attend. Tout est à jour.")).toBeInTheDocument();
  expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
});
