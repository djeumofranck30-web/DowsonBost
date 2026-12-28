import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import { mockApi, renderPage } from "../test/utils";
import { ProposeToSchools } from "./ProposeToSchools";

it("proposes an offer to every school in one click", async () => {
  mockApi({
    "/api/company/offers/3/schools": (init?: RequestInit) =>
      init?.method === "POST" ? { schools: 0, proposed: 4 } : { schools: 4, proposed: 0 },
  });
  renderPage(<ProposeToSchools offerId={3} />);
  expect(await screen.findByText(/^Écoles et CFA à qui la proposer, dans toute la France : 4\./)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Proposer aux écoles" }));
  expect(await screen.findByText(/^Offre proposée à 4 école/)).toBeInTheDocument();
});
