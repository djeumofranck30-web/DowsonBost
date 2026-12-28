import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { mockApi, renderPage } from "../test/utils";
import { ReadyReplies } from "./ReadyReplies";

function Composer({ candidate }: { candidate: string }) {
  const [text, setText] = useState("");
  return (
    <>
      <ReadyReplies candidate={candidate} text={text} onPick={setText} />
      <textarea aria-label="Message" value={text} onChange={(event) => setText(event.target.value)} />
    </>
  );
}

afterEach(() => vi.unstubAllGlobals());

it("writes a ready reply with the first name, without losing the text", async () => {
  mockApi({ "/api/company/replies": { replies: [{ id: 1, name: "Visite", body: "{prenom}, venez à l'atelier." }] } });
  renderPage(<Composer candidate="Léa Petit" />);
  const box = screen.getByLabelText("Message");
  await userEvent.click(screen.getByRole("button", { name: "Choisir une réponse prête" }));
  await userEvent.click(screen.getByRole("button", { name: "Bien reçu" }));
  expect(box).toHaveValue("Bonjour Léa, merci pour votre candidature. Nous la lisons et nous revenons vers vous dans les prochains jours.");
  await userEvent.clear(box);
  await userEvent.type(box, "Merci !");
  await userEvent.click(screen.getByRole("button", { name: "Choisir une réponse prête" }));
  await userEvent.click(await screen.findByRole("button", { name: "Visite" }));
  expect(box).toHaveValue("Merci !\n\nLéa, venez à l'atelier.");
});

it("keeps a message without the name of this candidate", async () => {
  const bodies: object[] = [];
  mockApi({
    "/api/company/replies": (init?: RequestInit) => {
      if (init?.body) bodies.push(JSON.parse(String(init.body)));
      return { replies: [] };
    },
  });
  renderPage(<Composer candidate="Léa Petit" />);
  await userEvent.type(screen.getByLabelText("Message"), "Bonjour Léa, à lundi.");
  await userEvent.click(screen.getByRole("button", { name: "Garder ce message pour plus tard" }));
  await userEvent.type(screen.getByLabelText(/Nom de cette réponse/), "Lundi{Enter}");
  expect(bodies).toEqual([{ name: "Lundi", body: "Bonjour {prenom}, à lundi." }]);
});
