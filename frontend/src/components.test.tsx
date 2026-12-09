import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DashboardPage } from "./Dashboard";
import { Pagination, displayStatus, isActive } from "./components";
import type { Dashboard, Status } from "./types";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const empty: Dashboard = {
  total_analyses: 0, statuses: {}, diagnoses: { uncertain: 0 }, proposed_patches: 0, validated_patches: 0,
  repair_success_rate: null, average_execution_seconds: null, providers: [], recent_analyses: [], recent_projects: [],
};

function dashboard() {
  render(<MemoryRouter><DashboardPage /></MemoryRouter>);
}

describe("Dashboard", () => {
  it("shows the loading state and a first-use action on an empty database", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json(empty)));
    dashboard();
    expect(screen.getByRole("status").textContent).toContain("Chargement");
    expect(await screen.findByText("Aucune analyse enregistrée")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Détecter un projet" }).getAttribute("href")).toBe("/new");
    expect(screen.queryByText("Incertain")).toBeNull();
  });

  it("displays categories and provider errors from the API", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({
      ...empty, total_analyses: 9, diagnoses: { bug_probable: 3 }, providers: [{ provider: "groq", calls: 5, errors: 2 }],
    })));
    dashboard();
    expect(await screen.findByText("Bug probable")).toBeTruthy();
    expect(screen.getByText("5 appels · 2 erreurs")).toBeTruthy();
    expect(screen.getByText("9")).toBeTruthy();
  });

  it("reports a server error and retries when requested", async () => {
    const fetcher = vi.fn().mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce(Response.json(empty));
    vi.stubGlobal("fetch", fetcher);
    dashboard();
    expect((await screen.findByRole("alert")).textContent).toContain("serveur local est inaccessible");
    fireEvent.click(screen.getByRole("button", { name: "Réessayer" }));
    expect(await screen.findByText("Aucune analyse enregistrée")).toBeTruthy();
    expect(fetcher).toHaveBeenCalledTimes(2);
  });
});

it("paginates and prevents a request before the first page", () => {
  const turn = vi.fn();
  render(<Pagination total={26} limit={20} offset={0} turn={turn} />);
  expect((screen.getByRole("button", { name: "Précédent" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Suivant" }));
  expect(turn).toHaveBeenCalledWith(20);
});

it("keeps the recurring operation state distinct from the persisted analysis state", () => {
  const status: Status = {
    id: "fixture", status: "completed", created_at: "", updated_at: "", summary: null, error: null,
    activity: { task: "validate", state: "running", stage: "full", updated_at: "", error: null },
  };
  expect(displayStatus(status)).toBe("running");
  expect(isActive(status)).toBe(true);
  const done = { ...status, activity: { ...status.activity!, state: "completed" } };
  expect(displayStatus(done)).toBe("completed");
  expect(isActive(done)).toBe(false);
});
