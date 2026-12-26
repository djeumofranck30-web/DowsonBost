import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import type { User } from "../api/types";
import { mockApi, renderPage } from "../test/utils";
import { CvStyle } from "./CvStyle";

const session = vi.hoisted(() => ({ current: {} as { user: unknown; setUser: unknown } }));
vi.mock("../auth/AuthContext", () => ({ useAuth: () => session.current }));
afterEach(() => vi.unstubAllGlobals());

function Page({ preview }: { preview: () => Promise<Blob> }) {
  const [user, setUser] = useState({ id: 1, cv_template: "", cv_color: "" } as User);
  session.current = { user, setUser };
  return <CvStyle preview={preview} hint="" />;
}

it("saves the look at once, and draws the preview only when asked", async () => {
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:cv", revokeObjectURL: () => undefined }));
  const fetchMock = mockApi({
    "/api/users/me/cv-style": (init?: RequestInit) => ({ user: { id: 1, ...JSON.parse(init!.body as string) } }),
  });
  const preview = vi.fn(async () => new Blob(["png"]));
  renderPage(<Page preview={preview} />);

  expect(screen.getByRole("radio", { name: /Classique/ })).toBeChecked();
  expect(screen.getByRole("radio", { name: "Bleu marine" })).toBeChecked();

  // The colours of the profession are not a choice.
  await userEvent.click(screen.getByRole("radio", { name: /Selon le métier/ }));
  await waitFor(() => expect(screen.queryByRole("radio", { name: "Vert" })).not.toBeInTheDocument());
  await waitFor(() => expect(screen.getByRole("radio", { name: /Classique/ })).toBeEnabled());

  await userEvent.click(screen.getByRole("radio", { name: /Classique/ }));
  await userEvent.click(await screen.findByRole("radio", { name: "Vert" }));
  await waitFor(() => expect(screen.getByRole("radio", { name: "Vert" })).toBeChecked());
  expect(fetchMock.mock.calls.map(([, init]) => JSON.parse(init!.body as string))).toEqual([
    { cv_template: "profession", cv_color: "navy" },
    { cv_template: "classic", cv_color: "navy" },
    { cv_template: "classic", cv_color: "green" },
  ]);
  expect(preview).not.toHaveBeenCalled();

  await userEvent.click(screen.getByRole("button", { name: "Voir l'aperçu" }));
  expect(await screen.findByAltText("Aperçu du CV")).toBeInTheDocument();
  await waitFor(() => expect(screen.getByRole("radio", { name: /Moderne/ })).toBeEnabled());
  await userEvent.click(screen.getByRole("radio", { name: /Moderne/ }));
  await waitFor(() => expect(preview).toHaveBeenCalledTimes(2));
});
