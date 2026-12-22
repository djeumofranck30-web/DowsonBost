import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { mockApi, renderPage } from "../test/utils";
import { ProfilePage } from "./ProfilePage";

const user = {
  id: 1,
  email: "jane@example.com",
  full_name: "Jane Doe",
  target_job_title: "Dev Python",
  contract_type: "CDI",
  country: "France",
  selected_countries: ["France"],
  admin_regions: ["Île-de-France"],
  selected_departments: [{ code: "75", name: "Paris", region: "Île-de-France" }],
  selected_cities: ["Paris"],
  work_mode: "tous",
  salary_min: 0,
  daily_rate: 450,
};

vi.mock("../auth/AuthContext", () => ({ useAuth: () => ({ user, setUser: vi.fn(), logout: vi.fn() }) }));
afterEach(() => vi.unstubAllGlobals());

function setup() {
  const fetchMock = mockApi({
    "/api/users/me": { message: "Profil enregistré.", user },
    "/api/meta/options": { contract_types: ["CDI", "Freelance"], countries: ["France"] },
    "/api/geo": [],
  });
  renderPage(<ProfilePage />);
  const saved = () => {
    const call = fetchMock.mock.calls.find(([url, init]) => url === "/api/users/me" && init?.method === "PATCH");
    return call && JSON.parse(call[1]!.body as string);
  };
  return saved;
}

it("saves the remote-work and salary filters", async () => {
  const saved = setup();
  await userEvent.selectOptions(screen.getByLabelText("Télétravail"), "remote");
  await userEvent.type(screen.getByLabelText(/Salaire minimum/), "42000");
  expect(screen.queryByLabelText(/Tarif journalier/)).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Enregistrer le profil" }));
  expect(await screen.findByText("Profil enregistré.")).toBeInTheDocument();
  expect(saved()).toMatchObject({ work_mode: "remote", salary_min: 42000, daily_rate: 450 });
});

it("asks a freelancer for a daily rate instead, and an empty box removes it", async () => {
  const saved = setup();
  await screen.findByRole("option", { name: "Freelance" });
  await userEvent.selectOptions(screen.getByLabelText("Contrat"), "Freelance");
  expect(screen.queryByLabelText(/Salaire minimum/)).not.toBeInTheDocument();
  await userEvent.clear(screen.getByLabelText(/Tarif journalier/));
  await userEvent.click(screen.getByRole("button", { name: "Enregistrer le profil" }));
  await screen.findByText("Profil enregistré.");
  expect(saved()).toMatchObject({ contract_type: "Freelance", daily_rate: 0 });
});
