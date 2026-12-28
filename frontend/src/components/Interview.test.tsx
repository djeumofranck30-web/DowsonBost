import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import type { Application, Interview, MyApplication } from "../api/company";
import { formatMoment } from "../lib/format";
import { mockApi, renderPage } from "../test/utils";
import { CandidateInterview, CompanyInterview } from "./Interview";

afterEach(() => vi.unstubAllGlobals());

const SLOTS = ["2035-01-08T09:00:00+00:00", "2035-01-09T13:00:00+00:00"];
const interview = (changes: Partial<Interview> = {}): Interview => ({
  status: "proposed", slots: SLOTS, starts_at: null, duration: 45, mode: "video", place: "https://visio.example.com/a", note: "Avec Rita", answer: "", ...changes,
});
const received = (changes: Partial<Application> = {}): Application => ({
  id: 5, offer_id: 3, offer_title: "Dev", candidate_id: 7, name: "Jeanne Martin", status: "received", score: 80, seen: true, created_at: "2026-12-01T10:00:00Z", ...changes,
});
const mine = (value: Interview): MyApplication => ({
  id: 5, offer_id: 3, status: "interview", created_at: "2026-12-01T10:00:00Z", title: "Dev", company: "Acme", interview: value,
});
const sent = (fetchMock: ReturnType<typeof mockApi>, method: string) =>
  fetchMock.mock.calls.filter(([, init]) => init?.method === method).map(([url, init]) => [url, init!.body ? JSON.parse(init!.body as string) : null]);

it("lets a company propose dates in its own time", async () => {
  const fetchMock = mockApi({
    "/api/company/applications/5/interview": { ok: true },
    "/api/company": { company: { address: "1 rue de Paris", postal_code: "75001", city: "Paris" }, offers: [] },
  });
  renderPage(<AuthProvider><CompanyInterview application={received()} /></AuthProvider>);
  await userEvent.click(screen.getByRole("button", { name: "Proposer un entretien" }));
  fireEvent.change(screen.getByLabelText("Date 1"), { target: { value: "2035-01-08T10:00" } });
  await userEvent.click(screen.getByRole("button", { name: "Ajouter une date" }));
  await userEvent.selectOptions(screen.getByLabelText("Type d'entretien"), "En visio");
  expect(screen.getByLabelText("Lien de la visio")).toHaveValue("");
  await userEvent.selectOptions(screen.getByLabelText("Type d'entretien"), "Sur place");
  await waitFor(() => expect(screen.getByLabelText("Adresse")).toHaveValue("1 rue de Paris, 75001 Paris"));
  await userEvent.click(screen.getByRole("button", { name: "Envoyer au candidat" }));
  await waitFor(() => expect(sent(fetchMock, "PUT")).toHaveLength(1));
  expect(sent(fetchMock, "PUT")[0][1]).toMatchObject({
    slots: [new Date("2035-01-08T10:00").toISOString()], duration: 30, mode: "onsite", place: "1 rue de Paris, 75001 Paris",
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
  });
});

it("asks twice before cancelling, and offers nothing once the application is refused", async () => {
  const fetchMock = mockApi({ "/api/company": { ok: true, offers: [] } });
  const { unmount } = renderPage(<AuthProvider><CompanyInterview application={received({ interview: interview({ status: "accepted", starts_at: SLOTS[0] }) })} /></AuthProvider>);
  expect(screen.getByText(`Entretien confirmé : ${formatMoment(SLOTS[0])}`)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Annuler l'entretien" }));
  expect(sent(fetchMock, "DELETE")).toEqual([]);
  await userEvent.click(screen.getByRole("button", { name: "Confirmer l'annulation" }));
  await waitFor(() => expect(sent(fetchMock, "DELETE")).toHaveLength(1));
  unmount();
  renderPage(<AuthProvider><CompanyInterview application={received({ status: "rejected", interview: interview({ status: "cancelled" }) })} /></AuthProvider>);
  expect(screen.getByText("Entretien annulé")).toBeInTheDocument();
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
});

it("lets a candidate pick one of the dates still to come", async () => {
  const fetchMock = mockApi({ "/api/company-applications/5/interview": { ok: true } });
  renderPage(<CandidateInterview application={mine(interview({ slots: ["2020-01-01T09:00:00+00:00", ...SLOTS] }))} />);
  expect(screen.queryByRole("button", { name: "Ajouter à mon agenda" })).not.toBeInTheDocument();
  expect(screen.getAllByRole("radio")).toHaveLength(2);
  expect(screen.getByRole("link", { name: "Ouvrir le lien de la visio" })).toHaveAttribute("href", "https://visio.example.com/a");
  const confirm = screen.getByRole("button", { name: "Confirmer cette date" });
  expect(confirm).toBeDisabled();
  await userEvent.click(screen.getByLabelText(formatMoment(SLOTS[1])));
  await userEvent.click(confirm);
  await waitFor(() => expect(sent(fetchMock, "POST")).toEqual([["/api/company-applications/5/interview", { starts_at: SLOTS[1], message: "" }]]));
});

it("lets a candidate say that no date suits them, or that they can no longer come", async () => {
  const fetchMock = mockApi({ "/api/company-applications/5/interview": { ok: true } });
  const { unmount } = renderPage(<CandidateInterview application={mine(interview())} />);
  await userEvent.click(screen.getByRole("button", { name: "Aucune date ne me convient" }));
  await userEvent.type(screen.getByLabelText("Votre message à l'entreprise (facultatif)"), "Plutôt jeudi");
  await userEvent.click(screen.getByRole("button", { name: "Envoyer ma réponse" }));
  await waitFor(() => expect(sent(fetchMock, "POST")[0][1]).toEqual({ starts_at: null, message: "Plutôt jeudi" }));
  unmount();
  renderPage(<CandidateInterview application={mine(interview({ status: "accepted", starts_at: SLOTS[0] }))} />);
  expect(screen.getByRole("button", { name: "Je ne peux plus venir" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Ajouter à mon agenda" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Google Agenda" })).toHaveAttribute("href", expect.stringContaining("dates=20350108T090000Z"));
});
