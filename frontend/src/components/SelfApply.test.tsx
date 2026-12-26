import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mockApi, renderPage } from "../test/utils";
import { SelfApply } from "./SelfApply";

const FILE = { id: 3, kind: "pdf", uploaded_at: "2026-12-01T10:00:00Z" };
const downloads: string[] = [];

beforeEach(() => {
  downloads.length = 0;
  URL.createObjectURL = () => "blob:x";
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    downloads.push(this.download);
  });
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function setup(offer: object, file: object | null = FILE) {
  const onClose = vi.fn();
  const onPrepare = vi.fn();
  const fetchMock = mockApi({
    "/api/results/1/documents/pdf": {},
    "/api/results/1": { result_id: 1, analysis_id: 7, ...offer },
    "/api/me/cv-file/content": {},
    "/api/me/cv-file": { file },
    "/api/applications": { ok: true },
  });
  renderPage(<SelfApply resultId={1} link="https://example.com/1" onClose={onClose} onPrepare={onPrepare} />);
  const body = (path: string) => {
    const call = fetchMock.mock.calls.find(([url]) => url === path);
    return call && JSON.parse(call[1]!.body as string);
  };
  return { body, onClose, onPrepare };
}

it("proposes the adapted CV, downloads the chosen one and records it", async () => {
  const { body, onClose } = setup({ adapted_cv_text: "Mon CV", confirmed_skills: [] });
  expect(await screen.findByRole("radio", { name: /CV adapté/ })).toBeChecked();
  await userEvent.click(screen.getByRole("button", { name: "1. Télécharger ce CV" }));
  await waitFor(() => expect(downloads).toHaveLength(1));
  expect(body("/api/results/1/documents/pdf")).toEqual({ kind: "cv", text: "Mon CV" });

  await userEvent.click(screen.getByRole("radio", { name: /Mon CV d'origine/ }));
  await userEvent.click(screen.getByRole("button", { name: "1. Télécharger ce CV" }));
  await waitFor(() => expect(downloads).toHaveLength(2));
  expect(downloads[1]).toBe("CV.pdf");

  // Nothing is recorded before the candidate says it.
  expect(screen.queryByRole("button", { name: "Oui, j'ai postulé" })).toBeNull();
  const site = screen.getByRole("link", { name: "2. Ouvrir le site de l'offre" });
  expect(site).toHaveAttribute("href", "https://example.com/1");
  await userEvent.click(site);
  expect(body("/api/applications")).toBeUndefined();
  await userEvent.click(screen.getByRole("button", { name: "Oui, j'ai postulé" }));
  await waitFor(() => expect(onClose).toHaveBeenCalled());
  expect(body("/api/applications")).toEqual({ result_id: 1, channel: "manual", status: "applied", cv: "original" });
});

it("falls back to the original CV when the adapted one was never checked", async () => {
  const { onPrepare } = setup({ adapted_cv_text: "Mon CV", confirmed_skills: null });
  expect(await screen.findByRole("radio", { name: /Mon CV d'origine/ })).toBeChecked();
  expect(screen.getByRole("radio", { name: /CV adapté/ })).toBeDisabled();
  await userEvent.click(screen.getByRole("button", { name: "Préparer le CV adapté" }));
  expect(onPrepare).toHaveBeenCalled();
});

it("still opens the site when there is no CV file, and offers to add one", async () => {
  const { body } = setup({}, null);
  expect(await screen.findByRole("button", { name: "Joindre mon CV" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "1. Télécharger ce CV" })).toBeDisabled();
  await userEvent.click(screen.getByRole("link", { name: "2. Ouvrir le site de l'offre" }));
  await userEvent.click(screen.getByRole("button", { name: "Oui, j'ai postulé" }));
  await waitFor(() => expect(body("/api/applications")).toMatchObject({ cv: null }));
});

it("says that the offer is gone before anything else, and lets the candidate go on", async () => {
  mockApi({
    "/api/results/1/availability": { status: "closed" },
    "/api/results/1": { result_id: 1, analysis_id: 7 },
    "/api/me/cv-file": { file: FILE },
  });
  const onDismiss = vi.fn();
  renderPage(<SelfApply resultId={1} link="https://example.com/1" onClose={vi.fn()} onDismiss={onDismiss} />);
  expect(await screen.findByText("Cette offre n'est plus en ligne.")).toBeInTheDocument();
  expect(screen.queryByRole("radio")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Retirer de ma liste" }));
  expect(onDismiss).toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "Continuer quand même" }));
  expect(screen.getByRole("link", { name: "2. Ouvrir le site de l'offre" })).toBeInTheDocument();
  expect(screen.getByText("Cette offre n'est plus en ligne.")).toBeInTheDocument();
});
