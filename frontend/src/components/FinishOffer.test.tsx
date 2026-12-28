import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { mockApi, renderPage } from "../test/utils";
import { FinishOffer } from "./FinishOffer";

afterEach(() => vi.unstubAllGlobals());

const person = (id: number, name: string, status: string) => ({ id, name, status, offer_id: 4 });

function open(people: object[], status = "published") {
  let offer = { id: 4, title: "Vendeur", status };
  const mock = mockApi({
    "/api/company/offers/4/finish": () => {
      offer = { ...offer, status: "closed" };
      return { rejected: 1 };
    },
    "/api/company/offers/4/applications": { applications: people },
    "/api/company/offers/4": () => offer,
  });
  renderPage(<FinishOffer offerId={4} />);
  return () => mock.mock.calls.filter(([, init]) => init?.method === "POST").map(([, init]) => init!.body);
}

it("closes the offer and answers the others, except those kept", async () => {
  const sent = open([person(1, "Léa", "hired"), person(2, "Karim", "received"), person(3, "Omar", "interview"), person(5, "Lina", "rejected")]);
  await userEvent.click(await screen.findByRole("button", { name: "Terminer ce recrutement" }));
  expect(screen.queryByLabelText("Léa")).not.toBeInTheDocument();
  expect(screen.queryByLabelText("Lina")).not.toBeInTheDocument();
  await userEvent.click(screen.getByLabelText("Omar"));
  expect(sent()).toEqual([]);
  await userEvent.click(screen.getByRole("button", { name: "Fermer l'offre et prévenir (1)" }));
  expect(await screen.findByText("L'offre est fermée. Candidats prévenus par e-mail : 1.")).toBeInTheDocument();
  expect(sent()).toEqual(['{"application_ids":[2]}']);
  await waitFor(() => expect(screen.queryByRole("button")).not.toBeInTheDocument());
});

it("asks nothing while nobody is hired, or once all is done", async () => {
  open([person(2, "Karim", "received")]);
  await waitFor(() => expect(screen.queryByText(/est-il pourvu/)).not.toBeInTheDocument());
  open([person(1, "Léa", "hired")], "closed");
  await waitFor(() => expect(screen.queryByText(/est-il pourvu/)).not.toBeInTheDocument());
});
