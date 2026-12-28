import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import { prefersStill } from "../lib/motion";
import { mockApi, renderPage } from "../test/utils";
import { Layout } from "./Layout";

afterEach(() => vi.unstubAllGlobals());

const workspace = (unread: number, status: string) => ({
  analyses: [],
  company_unread: unread,
  support_unread: 0,
  latest_job: { id: 4, status, analysis_id: status === "completed" ? 9 : null },
});

async function open(path: string) {
  let answer = workspace(1, "running");
  mockApi({ "/api/me/workspace": () => answer });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <AuthProvider>
          <Routes>
            <Route element={<Layout />}>
              <Route path="*" element={<p>Page</p>} />
            </Route>
          </Routes>
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await screen.findAllByText("1");
  return async (next: typeof answer) => {
    answer = next;
    await act(() => client.invalidateQueries({ queryKey: ["workspace"] }));
  };
}

it("announces a new message and a finished analysis, but nothing on opening", async () => {
  const update = await open("/profil");
  expect(screen.queryByText("Nouveau message")).toBeNull();

  await update(workspace(2, "completed"));
  expect(await screen.findByText("Nouveau message")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Lire" })).toHaveAttribute("href", "/messages");
  expect(screen.getByRole("link", { name: "Voir les offres" })).toHaveAttribute("href", "/analyse/9");

  await userEvent.click(screen.getAllByRole("button", { name: "Fermer" })[0]);
  expect(screen.queryByText("Nouveau message")).toBeNull();
});

it("does not announce a message on the page that shows it", async () => {
  const update = await open("/messages");
  await update(workspace(2, "running"));
  expect(await screen.findAllByText("2")).not.toHaveLength(0);
  expect(screen.queryByText("Nouveau message")).toBeNull();
});

it("takes the closed parts out of the menu, and says when they come back", async () => {
  mockApi({
    "/api/me/workspace": workspace(1, "completed"),
    "/api/meta/features": { closed: [{ key: "salaries", pages: ["/salaires"], message: "Nouveaux chiffres en préparation.", until: "2026-12-30T09:00:00Z" }] },
  });
  renderPage(
    <AuthProvider>
      <Routes>
        <Route element={<Layout />}>
          <Route path="*" element={<p>Page</p>} />
        </Route>
      </Routes>
    </AuthProvider>,
    "/salaires",
  );
  expect(await screen.findByRole("heading", { level: 1, name: "Cette page est fermée pour le moment" })).toBeInTheDocument();
  expect(screen.getByText("Nouveaux chiffres en préparation.")).toBeInTheDocument();
  expect(screen.getByText(/^Retour prévu le 30/)).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Salaires et compétences" })).toBeNull();
  expect(screen.queryByText("Page")).toBeNull();
  await userEvent.click(screen.getByRole("link", { name: "Alternance" }));
  expect(screen.getByText("Page")).toBeInTheDocument();
});

it("folds the other pages under one button, open on one of them", async () => {
  await open("/profil");
  const more = screen.getByRole("button", { name: "Voir plus" });
  const others = document.getElementById("menu-more")!;
  expect(others).toHaveAttribute("inert");
  expect(others).not.toContainElement(screen.getByRole("link", { name: "Alternance" }));
  await userEvent.click(more);
  expect(more).toHaveAttribute("aria-expanded", "true");
  expect(others).not.toHaveAttribute("inert");
});

it("does not hide the page being read", async () => {
  await open("/salaires");
  expect(document.getElementById("menu-more")).not.toHaveAttribute("inert");
  expect(screen.queryByRole("button", { name: "Voir plus" })).toBeNull();
});

it("stops the animations of the site, and starts them again", async () => {
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  await open("/profil");
  await userEvent.click(screen.getByRole("button", { name: "Couper les animations" }));
  expect(document.documentElement).toHaveAttribute("data-motion", "off");
  expect(prefersStill()).toBe(true);
  await userEvent.click(screen.getByRole("button", { name: "Remettre les animations" }));
  expect(prefersStill()).toBe(false);
});
