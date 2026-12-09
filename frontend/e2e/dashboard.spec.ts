import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";

const repo = fileURLToPath(new URL("../../", import.meta.url));

async function capture(page: Page, name: string) {
  const directory = process.env.TESTREPAIR_CAPTURE_DIR;
  if (!directory) return;
  mkdirSync(directory, { recursive: true });
  await page.screenshot({ path: join(directory, name + ".png"), fullPage: true, animations: "disabled" });
}

test("runs, reviews, validates and exports a real project from the dashboard", async ({ page }) => {
  const root = process.env.TESTREPAIR_E2E_ROOT!;
  const project = join(root, "Démo Café facturation");
  execFileSync(process.env.TESTREPAIR_PYTHON || "python", ["examples/dashboard_demo.py", project], { cwd: repo });
  const source = join(project, "billing", "fees.py");
  const original = readFileSync(source, "utf8");
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));

  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Vue d’ensemble" })).toBeVisible();
  await page.getByRole("link", { name: "Nouvelle analyse" }).last().click();
  await page.getByLabel("Chemin du projet").fill(project);
  await page.getByRole("button", { name: "Détecter le projet" }).click();
  await expect(page.getByRole("heading", { name: "Démo Café facturation" })).toBeVisible();
  await expect(page.getByText("pytest", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Paramètres d’exécution" })).toBeVisible();
  await page.getByLabel("J’autorise l’exécution du code de ce projet.").check();
  await page.getByRole("button", { name: "Lancer l’analyse" }).click();
  await expect(page.getByRole("heading", { name: "Résultats de test" })).toBeVisible();
  await expect(page.getByText(/test_rate_is_positive/)).toBeVisible();
  await page.getByRole("link", { name: "Diagnostic", exact: true }).click();
  await expect(page.getByText("Bug probable", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Preuves", exact: true })).toBeVisible();

  await page.getByRole("link", { name: "Correctifs", exact: true }).click();
  const diff = page.getByLabel("Diff du code");
  const removed = diff.getByText("-    return 1", { exact: true });
  const added = diff.getByText("+    return 2", { exact: true });
  await expect(added).toBeVisible();
  expect((await added.boundingBox())!.y).toBeGreaterThan((await removed.boundingBox())!.y);
  await capture(page, "review-dark");
  await page.getByRole("button", { name: "Approuver le correctif" }).click();
  let dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Annuler", exact: true }).click();
  await expect(page.getByRole("button", { name: "Appliquer à la copie" })).toHaveCount(0);
  await page.getByRole("button", { name: "Approuver le correctif" }).click();
  dialog = page.getByRole("dialog");
  await dialog.getByLabel("Note de revue").fill("Le retour correspond à l’exigence.");
  await dialog.getByRole("button", { name: "Approuver le correctif" }).click();
  await page.getByRole("button", { name: "Appliquer à la copie" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Appliquer à la copie" }).click();
  await page.getByRole("button", { name: "Lancer la validation" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Lancer la validation" }).click();
  await expect(page.getByRole("heading", { name: "Tests ciblés" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Suite complète" })).toBeVisible();

  await page.getByRole("link", { name: "Rapport et artefacts", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Artefacts" })).toBeVisible();
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("link", { name: "Exporter en Markdown" }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toMatch(/^analysis-[0-9a-f]{32}\.md$/);
  expect(readFileSync((await download.path())!, "utf8")).toContain("Démo Café facturation");
  await page.getByRole("navigation", { name: "Navigation principale" }).getByRole("link", { name: "Historique" }).click();
  await page.getByRole("searchbox", { name: "Rechercher" }).fill("Café");
  await page.getByRole("button", { name: "Filtrer" }).click();
  await expect(page.getByRole("link", { name: "Démo Café facturation" })).toBeVisible();
  await page.getByRole("navigation", { name: "Navigation principale" }).getByRole("link", { name: "Vue d’ensemble" }).click();
  await expect(page.getByRole("link", { name: "Démo Café facturation" }).first()).toBeVisible();
  await capture(page, "dashboard-desktop");
  expect(readFileSync(source, "utf8")).toBe(original);
  expect(errors).toEqual([]);
});

test("keeps navigation and settings usable on a narrow screen with reduced motion", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Vue d’ensemble" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Activité récente" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
  await capture(page, "dashboard-phone");
  await page.getByRole("button", { name: "Activer le thème clair" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.getByRole("link", { name: "Paramètres" }).click();
  await expect(page.getByRole("heading", { name: "Fournisseurs IA" })).toBeVisible();
  await expect(page.getByLabel("Remplacer la clé Groq")).toHaveValue("");
  await expect(page.getByRole("button", { name: "Tester Groq" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Enregistrer les paramètres" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
  await capture(page, "settings-phone");
});
