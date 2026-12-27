import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import "../lib/install";
import { AuthProvider, useAuth } from "../auth/AuthContext";
import { setToken } from "../api/client";
import { json, mockApi, renderPage } from "../test/utils";
import { PhoneCard } from "./PhoneCard";

const ALL = { messages: true, interviews: true, offers: true, week: true };
const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 Version/26.0 Mobile/15E148 Safari/604.1";

/** A browser that knows notifications; `subscribed`: already turned on. */
function browser({ subscribed = false, answer = "granted" } = {}) {
  const subscription = {
    endpoint: "https://fcm.googleapis.com/fcm/send/abc",
    toJSON: () => ({ keys: { p256dh: "point", auth: "secret" } }),
    unsubscribe: vi.fn(async () => ((state.current = null), true)),
  };
  const state: { current: typeof subscription | null } = { current: subscribed ? subscription : null };
  const pushManager = {
    getSubscription: async () => state.current,
    subscribe: vi.fn(async () => (state.current = subscription)),
  };
  const registration = { pushManager };
  const register = vi.fn(async () => registration);
  Object.defineProperty(navigator, "serviceWorker", {
    configurable: true,
    value: { register, ready: Promise.resolve(registration), getRegistration: async () => registration },
  });
  vi.stubGlobal("PushManager", class {});
  vi.stubGlobal("Notification", { permission: "default", requestPermission: vi.fn(async () => answer) });
  return { subscription, pushManager, register };
}

const sent = (fetchMock: ReturnType<typeof mockApi>, path: string) =>
  fetchMock.mock.calls.filter(([url, init]) => url === path && init?.method !== "GET").map(([, init]) => JSON.parse(init!.body as string));

beforeEach(() => localStorage.clear());
afterEach(() => {
  delete (navigator as { serviceWorker?: unknown }).serviceWorker;
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("turns notifications on, then lets the candidate choose, try and stop", async () => {
  const { pushManager, register, subscription } = browser();
  const fetchMock = mockApi({
    "/api/me/push": (init?: RequestInit) =>
      init?.method === "PUT" ? { choices: JSON.parse(init.body as string).choices } : { key: "site-key" },
    "/api/me/push/test": { sent: true },
    "/api/me/push/remove": { ok: true },
  });
  renderPage(<PhoneCard />);
  const button = await screen.findByRole("button", { name: "Activer les notifications" });
  await waitFor(() => expect(button).toBeEnabled());
  expect(register).not.toHaveBeenCalled();
  await userEvent.click(button);

  const offers = await screen.findByRole("checkbox", { name: /De nouvelles offres/ });
  expect(offers).toBeChecked();
  expect(pushManager.subscribe).toHaveBeenCalledWith({ userVisibleOnly: true, applicationServerKey: "site-key" });
  expect(sent(fetchMock, "/api/me/push")).toEqual([{ endpoint: subscription.endpoint, p256dh: "point", auth: "secret", choices: ALL }]);

  await userEvent.click(offers);
  await waitFor(() => expect(offers).not.toBeChecked());
  expect(sent(fetchMock, "/api/me/push")[1].choices).toEqual({ ...ALL, offers: false });

  await userEvent.click(screen.getByRole("button", { name: "Envoyer un essai" }));
  expect(await screen.findByText(/Essai envoyé/)).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "Désactiver les notifications" }));
  expect(await screen.findByRole("button", { name: "Activer les notifications" })).toBeInTheDocument();
  expect(subscription.unsubscribe).toHaveBeenCalled();
  expect(sent(fetchMock, "/api/me/push/remove")).toEqual([{ endpoint: subscription.endpoint }]);
});

it("keeps nothing when the candidate refuses", async () => {
  const { pushManager } = browser({ answer: "denied" });
  const fetchMock = mockApi({ "/api/me/push": { key: "site-key" } });
  renderPage(<PhoneCard />);
  const button = await screen.findByRole("button", { name: "Activer les notifications" });
  await waitFor(() => expect(button).toBeEnabled());
  await userEvent.click(button);
  expect(pushManager.subscribe).not.toHaveBeenCalled();
  expect(sent(fetchMock, "/api/me/push")).toEqual([]);
});

it("asks an iPhone for the icon first", () => {
  browser();
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue(IPHONE);
  mockApi({});
  renderPage(<PhoneCard />);
  expect(screen.getByText(/Sur l'écran d'accueil/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Activer les notifications" })).not.toBeInTheDocument();
});

it("offers to install when the browser allows it", async () => {
  mockApi({});
  renderPage(<PhoneCard />);
  expect(screen.getByText(/ne sait pas afficher/)).toBeInTheDocument();
  const prompt = vi.fn(async () => ({ outcome: "accepted" }));
  act(() => void window.dispatchEvent(Object.assign(new Event("beforeinstallprompt"), { prompt })));
  await userEvent.click(screen.getByRole("button", { name: "Installer DowsonBost" }));
  expect(prompt).toHaveBeenCalled();
  expect(screen.queryByRole("button", { name: "Installer DowsonBost" })).not.toBeInTheDocument();
});

function Account() {
  const { user, logout } = useAuth();
  return <button onClick={logout}>{user ? user.full_name : "personne"}</button>;
}

it("silences the browser when signing out, and when it announced someone else", async () => {
  const { subscription } = browser({ subscribed: true });
  setToken("tok");
  const routes = { "/api/users/me": { id: 1, full_name: "Jeanne" }, "/api/me/push/check": { choices: ALL as typeof ALL | null } };
  const fetchMock = mockApi(routes);
  const first = renderPage(<AuthProvider><Account /></AuthProvider>);
  const button = await screen.findByRole("button", { name: "Jeanne" });
  await waitFor(() => expect(sent(fetchMock, "/api/me/push/check")).toHaveLength(1));
  expect(subscription.unsubscribe).not.toHaveBeenCalled();
  await userEvent.click(button);
  await waitFor(() => expect(subscription.unsubscribe).toHaveBeenCalledTimes(1));
  first.unmount();

  const other = browser({ subscribed: true });
  setToken("tok");
  routes["/api/me/push/check"].choices = null;
  renderPage(<AuthProvider><Account /></AuthProvider>);
  await waitFor(() => expect(other.subscription.unsubscribe).toHaveBeenCalled());
});

it("keeps the notifications when the session ends by itself", async () => {
  const { subscription } = browser({ subscribed: true });
  setToken("old");
  vi.stubGlobal("fetch", vi.fn(async () => json({ detail: "Invalid token" }, 401)));
  renderPage(<AuthProvider><Account /></AuthProvider>);
  expect(await screen.findByRole("button", { name: "personne" })).toBeInTheDocument();
  await act(async () => undefined);
  expect(subscription.unsubscribe).not.toHaveBeenCalled();
});
