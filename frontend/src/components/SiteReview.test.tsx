import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { AuthProvider } from "../auth/AuthContext";
import { mockApi, renderPage } from "../test/utils";
import { SiteReviewPrompt } from "./SiteReview";

const NONE = { review: null, can_review: true, comment_private: false };
const ONLINE = {
  online: true, count: 2, average: 3, more: false, months: 24, days: 7,
  reviews: [{ id: 4, note: 1, comment: "Trop lent.", locale: "fr", kind: "candidate", used: "2026-12", published_at: "2026-12-29T10:00:00+00:00", changed_at: "" }],
};

afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
});

const prompt = () => renderPage(<AuthProvider><SiteReviewPrompt /></AuthProvider>);

it("sends the stars and the comment, then says thank you", async () => {
  const fetchMock = mockApi({
    "/api/me/site-review": (init?: RequestInit) =>
      init?.method === "PUT" ? { ...NONE, review: { ...JSON.parse(String(init.body)), status: "waiting", created_at: "" } } : NONE,
  });
  prompt();
  await userEvent.click(await screen.findByLabelText("4 sur 5"));
  await userEvent.type(screen.getByLabelText(/Ce qui vous a plu/), "Très clair");
  await userEvent.click(screen.getByRole("button", { name: "Donner mon avis" }));
  expect(await screen.findByText("Merci ! Votre avis est enregistré.")).toBeInTheDocument();
  const sent = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT");
  expect(JSON.parse(String(sent![1]!.body))).toEqual({ note: 4, comment: "Très clair" });
});

it("goes away for a month with Later, and never asks who has nothing to say yet", async () => {
  mockApi({ "/api/me/site-review": NONE });
  const first = prompt();
  await userEvent.click(await screen.findByRole("button", { name: "Plus tard" }));
  expect(screen.queryByText("Votre avis sur DowsonBost")).toBeNull();
  first.unmount();
  const fetchMock = mockApi({ "/api/me/site-review": NONE });
  prompt();
  await waitFor(() => expect(fetchMock).toHaveBeenCalled());
  expect(screen.queryByText("Votre avis sur DowsonBost")).toBeNull();
});

it("tells a minor that the comment stays private", async () => {
  mockApi({ "/api/me/site-review": { ...NONE, comment_private: true } });
  prompt();
  expect(await screen.findByText(/Votre commentaire reste privé/)).toBeInTheDocument();
});

it("shows the reviews to visitors, bad ones too, with their dates and how they are handled", async () => {
  mockApi({ "/api/site-reviews": ONLINE });
  renderPage(<AuthProvider><App /></AuthProvider>, "/avis");
  expect(await screen.findByText("Trop lent.")).toBeInTheDocument();
  expect(screen.getByText(/publié le 29 déc. 2026, site utilisé en décembre 2026/)).toBeInTheDocument();
  expect(screen.getByText(/Une mauvaise note n'est jamais un motif de refus/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Signaler cet avis" })).toBeInTheDocument();
});

it("keeps them off the home page while they are private", async () => {
  const fetchMock = mockApi({ "/api/site-reviews": { ...ONLINE, online: false, count: 0, average: null, reviews: [] } });
  renderPage(<AuthProvider><App /></AuthProvider>, "/");
  await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => url === "/api/site-reviews")).toBe(true));
  expect(screen.queryByText("Les avis sur DowsonBost")).toBeNull();
});
