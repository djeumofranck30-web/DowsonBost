import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { mockApi, renderPage } from "../test/utils";
import { SupportPage } from "./SupportPage";

afterEach(() => vi.unstubAllGlobals());

it("shows the thread and sends a message in the open conversation", async () => {
  const fetchMock = mockApi({
    "/api/api/support/conversations": {
      conversations: [{ id: 4, created_at: "2026-12-20T10:00:00Z", last_body: "Bonjour", last_at: null, last_role: "admin", unread: 1 }],
    },
    "/api/api/support/messages": (init?: RequestInit) =>
      init?.method === "POST"
        ? { message: "ok", item: {} }
        : {
            messages: [
              { id: 1, conversation_id: 4, sender_role: "admin", body: "Bonjour, comment puis-je aider ?", created_at: "2026-12-20T10:00:00Z", read_at: null },
            ],
          },
    "/api/me/workspace": {},
  });
  renderPage(<SupportPage />);

  expect(await screen.findByText("Bonjour, comment puis-je aider ?")).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("Votre message"), "Mon analyse bloque");
  await userEvent.click(screen.getByRole("button", { name: "Envoyer" }));

  const sent = fetchMock.mock.calls.find(([url, init]) => url === "/api/api/support/messages" && init?.method === "POST");
  expect(JSON.parse(sent![1]!.body as string)).toEqual({ body: "Mon analyse bloque", conversation_id: 4 });
});
