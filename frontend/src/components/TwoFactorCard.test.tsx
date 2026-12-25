import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import { mockApi, renderPage } from "../test/utils";
import { TwoFactorCard } from "./TwoFactorCard";

afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
});

it("turns it on: password, QR code, first code, then the recovery codes", async () => {
  localStorage.setItem("dowsonbost.token", "old");
  let enabled = false;
  const fetchMock = mockApi({
    "/api/users/me": { id: 1, full_name: "Rita" },
    "/api/me/two-factor": () => ({ enabled, recovery_left: enabled ? 10 : 0 }),
    "/api/me/two-factor/setup": { secret: "ABCDEFGH", uri: "otpauth://totp/x", qr: "data:image/svg+xml,x" },
    "/api/me/two-factor/enable": () => {
      enabled = true;
      return { recovery_codes: ["AAAA-BBBB-CCCC"], access_token: "new" };
    },
  });
  renderPage(
    <AuthProvider>
      <TwoFactorCard />
    </AuthProvider>,
  );
  await userEvent.click(await screen.findByText("Double authentification"));
  await userEvent.type(screen.getByLabelText("Mot de passe actuel"), "Secret123!{Enter}");
  expect(await screen.findByAltText("QR code à scanner")).toHaveAttribute("src", "data:image/svg+xml,x");
  expect(screen.getByText("ABCD EFGH")).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("Code à 6 chiffres"), "123456{Enter}");

  expect(await screen.findByText("AAAA-BBBB-CCCC")).toBeInTheDocument();
  expect(localStorage.getItem("dowsonbost.token")).toBe("new");
  const sent = fetchMock.mock.calls.find(([url]) => url === "/api/me/two-factor/enable")![1]!;
  expect(JSON.parse(sent.body as string)).toEqual({ code: "123456" });

  await userEvent.click(screen.getByRole("button", { name: "J'ai gardé mes codes" }));
  await waitFor(() => expect(screen.getByText(/Codes de secours restants : 10/)).toBeInTheDocument());
  expect(screen.queryByText("AAAA-BBBB-CCCC")).not.toBeInTheDocument();
});
