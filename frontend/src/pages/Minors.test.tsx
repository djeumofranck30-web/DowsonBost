import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { ageFrom, type AiAccess } from "../api/minors";
import { AiAccessCard } from "../components/AiAccessCard";
import { mockApi, renderPage } from "../test/utils";
import { ParentalConsentPage } from "./ParentalConsentPage";

afterEach(() => vi.unstubAllGlobals());

const access = (state: AiAccess["state"]): AiAccess => ({ state, minor: true, parent_email: "", asked_at: "", granted_at: "" });

it("counts whole years", () => {
  const today = new Date(2026, 11, 29);
  expect(["2008-12-29", "2008-12-30", "2010-01-01", "0002-01-01", ""].map((day) => ageFrom(day, today))).toEqual([18, 17, 16, null, null]);
});

it("asks a minor for the address of a parent, then waits for the answer", async () => {
  const fetchMock = mockApi({
    "/api/me/ai-access": access("ask_parent"),
    "/api/me/parental-consent": { ...access("waiting"), parent_email: "sophie@example.com", asked_at: "2026-12-29T10:00:00+00:00" },
  });
  renderPage(<AiAccessCard />);
  await userEvent.type(await screen.findByLabelText(/E-mail de votre parent/), "sophie@example.com");
  await userEvent.click(screen.getByRole("button", { name: "Envoyer la demande" }));
  expect(await screen.findByText("En attente de l'accord de votre parent")).toBeInTheDocument();
  expect(screen.getByText("sophie@example.com")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Renvoyer l'e-mail" })).toBeInTheDocument();
  const sent = fetchMock.mock.calls.find(([url]) => url === "/api/me/parental-consent")![1]!.body as string;
  expect(JSON.parse(sent)).toEqual({ parent_email: "sophie@example.com" });
});

it("asks an older account for its date of birth, and shows nothing once the AI is open", async () => {
  mockApi({ "/api/me/ai-access": access("ask_age"), "/api/me/birth-date": access("open") });
  const { container } = renderPage(<AiAccessCard />);
  await userEvent.type(await screen.findByLabelText(/Date de naissance/), "2000-05-31");
  await userEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
  await waitFor(() => expect(container).toBeEmptyDOMElement());
});

it("lets the parent agree, then take the agreement back", async () => {
  const request = { child: "Léa Martin", state: "waiting", parent_name: "", granted_at: "", ai_training: false };
  const fetchMock = mockApi({
    "/api/parental-consent/read": request,
    "/api/parental-consent/answer": (init?: RequestInit) =>
      JSON.parse(init!.body as string).agree ? { ...request, state: "granted", parent_name: "Sophie Martin", granted_at: "2026-12-29T10:00:00+00:00" } : { ...request, state: "withdrawn" },
  });
  renderPage(<ParentalConsentPage />, "/accord-parental#secret");
  expect(await screen.findByText("Mistral ne s'en sert pas pour entraîner ses modèles.")).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("Votre nom complet"), "Sophie Martin");
  await userEvent.click(screen.getByRole("button", { name: "Donner mon accord" }));
  expect(fetchMock.mock.calls.filter(([url]) => url === "/api/parental-consent/answer")).toHaveLength(0); // the box is not ticked
  await userEvent.click(screen.getByRole("checkbox"));
  await userEvent.click(screen.getByRole("button", { name: "Donner mon accord" }));
  expect(await screen.findByText(/Merci Sophie Martin/)).toBeInTheDocument();
  expect(JSON.parse(fetchMock.mock.calls.at(-1)![1]!.body as string)).toEqual({ token: "secret", agree: true, parent_name: "Sophie Martin" });
  await userEvent.click(screen.getByRole("button", { name: "Retirer mon accord" }));
  expect(await screen.findByText(/Votre accord est retiré/)).toBeInTheDocument();
});
