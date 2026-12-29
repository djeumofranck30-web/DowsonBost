import { fireEvent, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { EMPTY_BACKGROUND } from "../api/background";
import { EMPTY_OFFER } from "../api/company";
import { AuthProvider } from "../auth/AuthContext";
import { OfferPage } from "../pages/company/OfferPage";
import { mockApi, renderPage } from "../test/utils";

afterEach(() => vi.unstubAllGlobals());

const application = (id: number, name: string, status: string, more = {}) => ({
  id, offer_id: 3, offer_title: "Vendeur", candidate_id: id, name, status, score: 82, seen: true, created_at: "2026-12-20T10:00:00Z", ...more,
});
const candidate = (id: number, name: string, more = {}) => ({
  id, name, title: "", experience_level: "", contract_types: [], search_status: "", work_mode: "tous", places: [], diploma: "", languages: [], skills: [],
  profile: EMPTY_BACKGROUND, match: { score: 80, found: [], missing: [], preferred_found: [], preferred_missing: [], missing_languages: [], failed: [], unknown: [] },
  conversation_id: null, invited_offers: [], applied_offers: [], ...more,
});

function open(openings: number, applications: object[], candidates: object[] = []) {
  const mock = mockApi({
    "/api/company": { company: { name: "Acme", status: "approved" }, offers: [], unread: 0, support_unread: 0 },
    "/api/company/offers/3/move": { moved: 2 },
    "/api/company/offers/3/interviews": { invited: 1 },
    "/api/company/offers/3/invite": { invited: [21, 22] },
    "/api/company/offers/": { ...EMPTY_OFFER, id: 3, title: "Vendeur", status: "published", published_at: "", openings, applications, candidates },
  });
  renderPage(<AuthProvider><OfferPage /></AuthProvider>);
  return (path: string) => mock.mock.calls.filter(([url, init]) => String(url).endsWith(path) && init?.method === "POST").map(([, init]) => JSON.parse(init!.body as string));
}
const click = async (name: string) => userEvent.click(await screen.findByRole("button", { name }));

const PEOPLE = [
  application(1, "Jeanne Martin", "received"),
  application(2, "Paul Roy", "hired"),
  application(3, "Lina Petit", "interview", { interview: { status: "accepted", slots: [], starts_at: "2030-01-05T10:00:00Z", duration: 30, mode: "phone", place: "", note: "", answer: "" } }),
];

it("hires several candidates and says when it is more than the jobs", async () => {
  const sent = open(2, PEOPLE);
  expect(await screen.findByText("Recrutés : 1 sur 2")).toBeInTheDocument();
  expect(screen.getByText("Postes encore libres : 1")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Terminer ce recrutement" })).not.toBeInTheDocument();
  await click("Répondre à plusieurs candidats");
  await click("Tout cocher (2)");
  expect(screen.getByRole("button", { name: "Présélectionner (1)" })).toBeEnabled(); // Lina is already further
  await click("Recruter (2)");
  expect(screen.getByText("Jeanne Martin, Lina Petit")).toBeInTheDocument();
  expect(screen.getByText(/3 recrutés pour 2/)).toBeInTheDocument();
  expect(screen.getByText("Les entretiens prévus avec ces candidats sont annulés.")).toBeInTheDocument();
  expect(sent("/move")).toEqual([]);
  await click("Recruter et prévenir les candidats");
  expect(await screen.findByText("Candidats recrutés : 2. Chacun est prévenu par e-mail.")).toBeInTheDocument();
  expect(sent("/move")).toEqual([{ application_ids: [1, 3], status: "hired" }]);
});

it("proposes the same dates to those who have none", async () => {
  const sent = open(2, PEOPLE);
  await click("Répondre à plusieurs candidats");
  await click("Tout cocher (2)");
  await click("Proposer un entretien (1)");
  fireEvent.change(screen.getByLabelText("Date 1"), { target: { value: "2030-01-05T10:00" } });
  fireEvent.change(screen.getByLabelText("Adresse"), { target: { value: "1 rue de Paris" } });
  await click("Envoyer aux candidats (1)");
  expect(await screen.findByText(/^Entretiens proposés : 1 sur 1/)).toBeInTheDocument();
  expect(sent("/interviews")).toMatchObject([{ application_ids: [1], mode: "onsite", place: "1 rue de Paris" }]);
});

it("offers to finish once every job is filled", async () => {
  open(2, [application(1, "Jeanne Martin", "hired"), application(2, "Paul Roy", "hired")]);
  expect(await screen.findByText("Tous les postes de l'offre « Vendeur » sont pourvus (2).")).toBeInTheDocument();
  expect(screen.getByText("Recrutés : 2 sur 2")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Terminer ce recrutement" })).toBeInTheDocument();
});

it("shows no progress for a single job", async () => {
  open(1, [application(1, "Jeanne Martin", "received")]);
  expect(await screen.findByRole("heading", { name: "Jeanne Martin" })).toBeInTheDocument();
  expect(screen.queryByText(/^Recrutés :/)).not.toBeInTheDocument();
});

it("invites several candidates with one message", async () => {
  const sent = open(5, [], [candidate(21, "Léa B."), candidate(22, "Karim D."), candidate(23, "Omar S.", { invited_offers: [3] })]);
  await click("Inviter plusieurs candidats");
  expect(screen.queryByLabelText("Sélectionner Omar S.")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Envoyer les invitations (0)" })).toBeDisabled();
  await click("Tout cocher (2)");
  await click("Envoyer les invitations (2)");
  expect(await screen.findByText(/^Invitations envoyées : 2 sur 2/)).toBeInTheDocument();
  expect(sent("/invite")).toEqual([
    { candidate_ids: [21, 22], message: "Bonjour {prenom}, votre profil correspond à notre offre « Vendeur ». Souhaitez-vous postuler ?" },
  ]);
});
