import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import { mockApi, renderPage } from "../test/utils";
import { CompanyNews } from "./CompanyNews";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const item = { id: 1, kind: "news", title: "Un nouvel atelier", detail: "", body: "Nous ouvrons à Lyon.", image: "", created_at: "2026-12-20T10:00:00Z", company: { id: 4, name: "Acme", logo: "" }, followed: true };

it("shows the news with their company, and the whole text on request", async () => {
  // No layout in the tests: only the long text is taller than its two lines.
  vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockImplementation(function (this: HTMLElement) {
    return (this.textContent ?? "").length > 100 ? 90 : 0;
  });
  mockApi({ "/api/me/company-news": { news: [item, { ...item, id: 2, title: "Portes ouvertes", body: "Venez. ".repeat(40), followed: false }] } });
  renderPage(<AuthProvider><CompanyNews /></AuthProvider>);
  expect(await screen.findByText("Un nouvel atelier")).toBeInTheDocument();
  expect(screen.getAllByRole("link", { name: "Acme" })[0]).toHaveAttribute("href", "/entreprises/4-acme");
  expect(screen.getAllByText("Suivie")).toHaveLength(1);
  expect(screen.queryByRole("button", { name: "Lire la suite : Un nouvel atelier" })).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Lire la suite : Portes ouvertes" }));
  expect(screen.getByRole("button", { name: "Réduire : Portes ouvertes" })).toHaveAttribute("aria-expanded", "true");
});

it("counts a piece of news once it is on the screen", async () => {
  let appear: IntersectionObserverCallback = () => {};
  vi.stubGlobal("IntersectionObserver", class {
    constructor(callback: IntersectionObserverCallback) {
      appear = callback;
    }
    observe() {}
    disconnect() {}
  });
  const mock = mockApi({ "/api/me/company-news": { news: [item] }, "/api/company-posts/1/view": { ok: true } });
  renderPage(<AuthProvider><CompanyNews /></AuthProvider>);
  await screen.findByText("Un nouvel atelier");
  const counted = () => mock.mock.calls.filter(([url]) => url === "/api/company-posts/1/view").length;
  expect(counted()).toBe(0);
  act(() => appear([{ isIntersecting: true } as IntersectionObserverEntry], {} as IntersectionObserver));
  await waitFor(() => expect(counted()).toBe(1));
});
