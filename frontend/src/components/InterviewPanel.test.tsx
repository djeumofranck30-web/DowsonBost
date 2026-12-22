import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { mockApi, renderPage } from "../test/utils";
import { InterviewPanel } from "./InterviewPanel";

afterEach(() => vi.unstubAllGlobals());

const PREP = {
  questions: [{ question: "Parlez-moi de vous.", advice: "Votre parcours en bref.", answer: "Je suis développeuse." }],
  to_ask: ["Comment est organisée l'équipe ?"],
};

it("asks the AI only when the candidate clicks", async () => {
  const fetchMock = mockApi({ "/api/results/3/interview": PREP, "/api/results/3": { result_id: 3, interview_prep: null } });
  renderPage(<InterviewPanel resultId={3} />);

  const button = await screen.findByRole("button", { name: "Voir les questions probables" });
  expect(fetchMock.mock.calls.some(([url]) => url === "/api/results/3/interview")).toBe(false);
  await userEvent.click(button);
  expect(await screen.findByText("Parlez-moi de vous.")).toBeInTheDocument();
  expect(screen.getByText("Comment est organisée l'équipe ?")).toBeInTheDocument();
});

it("shows a stored preparation without asking the AI again", async () => {
  const fetchMock = mockApi({ "/api/results/3": { result_id: 3, interview_prep: PREP } });
  renderPage(<InterviewPanel resultId={3} />);

  expect(await screen.findByText("Je suis développeuse.")).toBeInTheDocument();
  expect(fetchMock.mock.calls.every(([, init]) => (init?.method ?? "GET") === "GET")).toBe(true);
});
