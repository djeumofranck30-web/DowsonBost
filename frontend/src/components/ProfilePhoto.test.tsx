import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { json, renderPage } from "../test/utils";
import { ProfilePhotoEditor } from "./ProfilePhoto";

afterEach(() => vi.unstubAllGlobals());

it("uploads a photo and shows it", async () => {
  let stored = false;
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === "PUT") {
      stored = true;
      return json({ message: "Photo enregistrée." });
    }
    if (url === "/api/users/me/photo") {
      return stored ? new Response("img", { headers: { "Content-Type": "image/jpeg" } }) : json({ detail: "Aucune photo." }, 404);
    }
    return json({}, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
  URL.createObjectURL = vi.fn(() => "blob:photo");
  URL.revokeObjectURL = vi.fn();
  renderPage(<ProfilePhotoEditor userId={1} name="Jane Doe" />);

  expect(await screen.findByText("JD")).toBeTruthy();
  const file = new File(["img"], "me.png", { type: "image/png" });
  await userEvent.upload(screen.getByLabelText("Choisir une photo"), file);

  await waitFor(() => expect(stored).toBe(true));
  await waitFor(() => expect(screen.getByAltText("Photo de Jane Doe").getAttribute("src")).toBe("blob:photo"));
  const put = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT");
  expect((put?.[1]?.body as FormData).get("photo")).toBeInstanceOf(File);
  expect(screen.getByRole("button", { name: "Retirer" })).toBeTruthy();
});

it("refuses a photo over 3 MB before sending it", async () => {
  const fetchMock = vi.fn(async (_url: string, _init?: RequestInit) => json({ detail: "Aucune photo." }, 404));
  vi.stubGlobal("fetch", fetchMock);
  renderPage(<ProfilePhotoEditor userId={2} name="Sam" />);
  const big = new File([new Uint8Array(3 * 1024 * 1024 + 1)], "big.jpg", { type: "image/jpeg" });
  await userEvent.upload(screen.getByLabelText("Choisir une photo"), big);
  expect(await screen.findByText("La photo dépasse 3 Mo.")).toBeTruthy();
  expect(fetchMock.mock.calls.some(([, init]) => init?.method === "PUT")).toBe(false);
});
