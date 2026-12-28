import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import type { Application } from "../api/company";
import { mockApi, renderPage } from "../test/utils";
import { ApplicationNotes } from "./ApplicationNotes";

afterEach(() => vi.unstubAllGlobals());

const note = { id: 5, author: "Rita Holm", mine: true, body: "À rappeler", created_at: "2026-12-20T10:00:00Z", updated_at: "2026-12-20T10:00:00Z" };
const application: Application = {
  id: 4, offer_id: 3, offer_title: "Dev", candidate_id: 7, name: "Jeanne Martin", status: "received", score: 82, seen: true, created_at: "2026-12-20T10:00:00Z",
  notes: [note, { ...note, id: 6, author: "Paul Roy", mine: false, body: "Bon échange" }],
};
const sent = (fetchMock: ReturnType<typeof mockApi>, method: string) => fetchMock.mock.calls.find(([, init]) => init?.method === method);

it("adds a note after telling the recruiter who may read it", async () => {
  const fetchMock = mockApi({ "/api/company/applications/4/notes": { ok: true } });
  renderPage(<AuthProvider><ApplicationNotes application={{ ...application, notes: [] }} /></AuthProvider>);
  await userEvent.click(screen.getByRole("button", { name: "Ajouter une note" }));
  expect(screen.getByText(/Restez professionnel/)).toBeInTheDocument();
  const field = screen.getByLabelText(/Nouvelle note/);
  expect(screen.getByRole("button", { name: "Enregistrer" })).toBeDisabled();
  await userEvent.type(field, "Très bon profil");
  await userEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
  await vi.waitFor(() => expect(field).toHaveValue(""));
  expect(JSON.parse(sent(fetchMock, "POST")![1]!.body as string)).toEqual({ body: "Très bon profil" });
});

it("lets only the author change or delete a note", async () => {
  const fetchMock = mockApi({ "/api/company/notes/5": { ok: true } });
  renderPage(<AuthProvider><ApplicationNotes application={application} /></AuthProvider>);
  await userEvent.click(screen.getByRole("button", { name: "Notes privées (2)" }));
  expect(screen.getByText(/Paul Roy/)).toBeInTheDocument();
  expect(screen.getAllByRole("button", { name: "Modifier" })).toHaveLength(1);

  await userEvent.click(screen.getByRole("button", { name: "Modifier" }));
  await userEvent.type(screen.getByLabelText(/Modifier la note/), " lundi");
  await userEvent.click(screen.getAllByRole("button", { name: "Enregistrer" })[0]);
  await vi.waitFor(() => expect(sent(fetchMock, "PUT")).toBeDefined());
  expect(JSON.parse(sent(fetchMock, "PUT")![1]!.body as string)).toEqual({ body: "À rappeler lundi" });

  await userEvent.click(await screen.findByRole("button", { name: "Supprimer" }));
  expect(sent(fetchMock, "DELETE")).toBeUndefined();
  await userEvent.click(screen.getByRole("button", { name: "Confirmer la suppression" }));
  await vi.waitFor(() => expect(sent(fetchMock, "DELETE")![0]).toBe("/api/company/notes/5"));
});
