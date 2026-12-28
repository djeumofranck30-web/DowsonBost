import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { setToken } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";
import { mockApi, renderPage } from "../test/utils";

const OFFER = { title: "Vendeuse", company: "Nova", location: "Lyon", url: "https://www.site.example/offre/3", contract_type: "", published_at: "2026-12-20", description: "Accueillir et encaisser." };
const ADDRESS = `/enregistrer#${encodeURIComponent(JSON.stringify(OFFER))}`;

function open(path: string) {
  const fetchMock = mockApi({
    "/api/users/me": { id: 1, full_name: "Jane Doe", account_type: "candidate" },
    "/api/me/workspace": { analyses: [], support_unread: 0, latest_job: null },
    "/api/applications/tracked": (init?: RequestInit) => ({ result_id: 7, status: JSON.parse(String(init?.body)).status }),
  });
  renderPage(<AuthProvider><App /></AuthProvider>, path);
  return () => JSON.parse(String(fetchMock.mock.calls.find(([url]) => url === "/api/applications/tracked")?.[1]?.body));
}

afterEach(() => {
  setToken(null);
  sessionStorage.clear();
  vi.unstubAllGlobals();
});

it("keeps the offer sent by the extension, once checked", async () => {
  setToken("token");
  const sent = open(ADDRESS);
  expect(await screen.findByLabelText("Titre de l'offre")).toHaveValue("Vendeuse");
  await userEvent.type(screen.getByLabelText("Ville"), " 3e");
  await userEvent.click(screen.getByRole("button", { name: "Garder cette offre" }));
  expect(await screen.findByRole("heading", { name: "Offre enregistrée" })).toBeInTheDocument();
  expect(sent()).toEqual({ ...OFFER, location: "Lyon 3e", source: "site.example", status: "saved" });
  expect(screen.getByRole("link", { name: "M'entraîner à l'entretien" })).toHaveAttribute("href", "/simulation?candidature=7");
});

it("keeps an application already sent, with a link pasted by hand", async () => {
  setToken("token");
  const sent = open("/enregistrer");
  await userEvent.type(await screen.findByLabelText("Titre de l'offre"), "Serveuse");
  await userEvent.type(screen.getByLabelText("Lien de l'offre"), "site.example/4");
  await userEvent.click(screen.getByRole("button", { name: "J'ai déjà postulé" }));
  expect(await screen.findByRole("heading", { name: "Candidature ajoutée" })).toBeInTheDocument();
  expect(sent()).toMatchObject({ title: "Serveuse", url: "https://site.example/4", status: "applied", applied_on: expect.any(String) });
});

it("finds the offer again after signing in", async () => {
  open(ADDRESS);
  expect(await screen.findByRole("button", { name: "Se connecter" })).toBeInTheDocument();
  expect(sessionStorage.getItem("dowsonbost.return-to")).toBe(ADDRESS);
});

it("explains the bookmark and the extension, or the phone", async () => {
  setToken("token");
  open("/extension");
  const button = await screen.findByRole("link", { name: "+ DowsonBost" });
  expect(button.getAttribute("href")).toMatch(/^javascript:/);
  fireEvent.click(button);
  expect(screen.getByText(/Ce bouton ne sert pas ici/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Télécharger l'extension" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Téléphone" }));
  await waitFor(() => expect(screen.getByRole("link", { name: "Coller un lien" })).toHaveAttribute("href", "/enregistrer"));
});
