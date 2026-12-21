import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { mockApi, renderPage } from "../test/utils";
import { ForgotPasswordPage } from "./ForgotPasswordPage";

afterEach(() => vi.unstubAllGlobals());

it("opens the new-password step from the e-mailed recovery link", async () => {
  const fetchMock = mockApi({ "/api/auth/password-reset/confirm": { message: "Mot de passe mis à jour." } });
  renderPage(<ForgotPasswordPage />, "/mot-de-passe-oublie?reset_token=tok-12345678");

  expect(screen.queryByLabelText("E-mail")).toBeNull();
  await userEvent.type(screen.getByLabelText(/Nouveau mot de passe/), "Secret123!");
  await userEvent.type(screen.getByLabelText("Confirmer le mot de passe"), "Secret123!");
  await userEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/auth/password-reset/confirm");
  expect(JSON.parse(String(init?.body))).toEqual({ token: "tok-12345678", new_password: "Secret123!" });
});

it("starts with the identity step without a link", () => {
  renderPage(<ForgotPasswordPage />, "/mot-de-passe-oublie");
  expect(screen.getByLabelText("E-mail")).toBeTruthy();
});
