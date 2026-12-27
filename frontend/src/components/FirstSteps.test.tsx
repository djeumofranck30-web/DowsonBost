import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it } from "vitest";
import { renderPage } from "../test/utils";
import { FirstSteps, type FirstStep } from "./FirstSteps";

const step = (title: string, done: boolean): FirstStep => ({ icon: "send", title, why: `Pourquoi ${title}`, done, link: { to: `/${title}`, label: `Faire ${title}` } });

afterEach(() => localStorage.clear());

it("shows what is left, then goes away once everything is done", () => {
  const { unmount } = renderPage(<FirstSteps account={7} steps={[step("page", true), step("offre", false)]} />);
  expect(screen.getByRole("heading", { name: "Vos premiers pas : 1 sur 2" })).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Faire page" })).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Faire offre" })).toHaveAttribute("href", "/offre");
  unmount();
  renderPage(<FirstSteps account={7} steps={[step("page", true)]} />);
  expect(screen.queryByRole("heading")).not.toBeInTheDocument();
});

it("stays hidden for the account that asked, not for another", async () => {
  const steps = [step("offre", false)];
  const first = renderPage(<FirstSteps account={7} steps={steps} />);
  await userEvent.click(screen.getByRole("button", { name: "Masquer" }));
  expect(screen.queryByRole("heading")).not.toBeInTheDocument();
  first.unmount();
  const again = renderPage(<FirstSteps account={7} steps={steps} />);
  expect(screen.queryByRole("heading")).not.toBeInTheDocument();
  again.unmount();
  renderPage(<FirstSteps account={8} steps={steps} />);
  expect(screen.getByRole("heading")).toBeInTheDocument();
});
