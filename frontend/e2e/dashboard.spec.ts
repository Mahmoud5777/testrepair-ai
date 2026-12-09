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
  const analysisPath = new URL(page.url()).pathname;
  await expect(page.getByText(/test_rate_is_positive/)).toBeVisible();
  await page.getByRole("link", { name: "Diagnostic", exact: true }).click();
  await expect(page.getByText("Des tests ont échoué lors de l’exécution initiale.")).toBeVisible();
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
  const jsonDownload = page.waitForEvent("download");
  await page.getByRole("link", { name: "Exporter en JSON" }).click();
  const jsonFile = await jsonDownload;
  expect(JSON.parse(readFileSync((await jsonFile.path())!, "utf8")).validation.status).toBe("passed");
  const artifactDownload = page.waitForEvent("download");
  await page.getByRole("region", { name: "Tableau des artefacts" }).getByRole("link").first().click();
  expect((await artifactDownload).suggestedFilename()).toBeTruthy();
  await page.getByRole("navigation", { name: "Navigation principale" }).getByRole("link", { name: "Historique" }).click();
  await page.getByRole("searchbox", { name: "Rechercher" }).fill("Café");
  await page.getByRole("button", { name: "Filtrer" }).click();
  await expect(page.getByRole("link", { name: "Démo Café facturation" })).toBeVisible();
  await page.getByRole("navigation", { name: "Navigation principale" }).getByRole("link", { name: "Vue d’ensemble" }).click();
  await expect(page.getByRole("link", { name: "Démo Café facturation" }).first()).toBeVisible();
  await capture(page, "dashboard-desktop");
  await page.getByRole("link", { name: "Bug probable", exact: true }).click();
  await expect(page).toHaveURL(/category=bug_probable/);
  await expect(page.getByRole("link", { name: "Démo Café facturation" })).toBeVisible();
  await page.getByRole("navigation", { name: "Navigation principale" }).getByRole("link", { name: "Projets" }).click();
  await expect(page.getByRole("heading", { name: "Projets enregistrés" })).toBeVisible();
  await page.getByRole("link", { name: "Historique de Démo Café facturation" }).click();
  await expect(page).toHaveURL(/project_id=/);
  await expect(page.getByRole("link", { name: "Démo Café facturation" })).toBeVisible();

  await page.setViewportSize({ width: 320, height: 740 });
  for (const [suffix, heading] of [
    ["", "Résultats de test"], ["/diagnosis", "Diagnostic des échecs"], ["/patch", "Revue des correctifs"],
    ["/report", "Artefacts"],
  ]) {
    await page.goto(analysisPath + suffix);
    await expect(page.getByRole("heading", { name: heading })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
  }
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
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Aller au contenu" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator("main")).toBeFocused();
  await page.getByRole("link", { name: "Paramètres" }).click();
  await expect(page.getByRole("heading", { name: "Fournisseurs IA" })).toBeVisible();
  await expect(page.getByLabel("Remplacer la clé Groq")).toHaveValue("");
  await expect(page.getByRole("button", { name: "Tester Groq" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Enregistrer les paramètres" })).toBeVisible();
  await expect(page.getByText(/Gemini|OpenRouter/)).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
  await capture(page, "settings-phone");
  await page.setViewportSize({ width: 768, height: 1024 });
  await page.getByRole("link", { name: "TestRepair AI, accueil" }).click();
  await expect(page.getByRole("heading", { name: "Vue d’ensemble" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(768);
  await capture(page, "dashboard-tablet");
});

test("shows loading, a recoverable API error and an empty result after filtering", async ({ page }) => {
  let failFirstRequest: () => void = () => {};
  const release = new Promise<void>((resolve) => { failFirstRequest = resolve; });
  await page.route("**/api/dashboard/summary", async (route) => {
    await release;
    await route.abort();
  }, { times: 1 });
  await page.goto("/");
  await expect(page.getByRole("status")).toContainText("Chargement");
  failFirstRequest();
  await expect(page.getByRole("alert")).toContainText("Le serveur local est inaccessible");
  await page.getByRole("button", { name: "Réessayer" }).click();
  await expect(page.getByRole("heading", { name: "Activité récente" })).toBeVisible();
  await page.getByRole("navigation", { name: "Navigation principale" }).getByRole("link", { name: "Historique" }).click();
  await page.getByRole("searchbox", { name: "Rechercher" }).fill("Aucune correspondance fixture 123");
  await page.getByRole("button", { name: "Filtrer" }).click();
  await expect(page.getByText("Aucun résultat pour ces filtres")).toBeVisible();
  await page.getByRole("link", { name: "Réinitialiser les filtres" }).click();
  await expect(page.getByRole("searchbox", { name: "Rechercher" })).toHaveValue("");
});

test("saves Groq settings and asks before testing the saved configuration", async ({ page }) => {
  let probes = 0;
  await page.route("**/api/settings/llm/test", async (route) => {
    expect(route.request().postDataJSON()).toEqual({ provider: "groq", confirm: true });
    probes++;
    await route.fulfill({ json: { status: "unavailable", reason: "rate_limit", duration_seconds: 0.2 } });
  });
  await page.goto("/settings");
  const key = page.getByLabel("Remplacer la clé Groq");
  const testConnection = page.getByRole("button", { name: "Tester Groq", exact: true });
  await expect(testConnection).toBeDisabled();
  await key.fill("invalid-fixture-credential-never-sent");
  await page.getByLabel("Je confirme utiliser l’offre gratuite de Groq").check();
  await expect(page.getByText("Enregistre les paramètres Groq avant de tester la connexion.")).toBeVisible();
  const saved = page.waitForResponse((response) => response.url().endsWith("/api/settings/llm") &&
    response.request().method() === "PUT");
  await page.getByRole("button", { name: "Enregistrer les paramètres" }).click();
  const savedResult = await saved;
  expect(savedResult.ok()).toBeTruthy();
  expect(await savedResult.text()).not.toContain("invalid-fixture-credential-never-sent");
  await expect(page.getByText("Paramètres enregistrés.")).toBeVisible();
  await expect(key).toHaveValue("");
  await testConnection.click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(probes).toBe(0);
  await testConnection.click();
  await page.getByRole("dialog").getByRole("button", { name: "Envoyer la requête de test" }).click();
  await expect(page.getByRole("alert")).toContainText("Groq limite temporairement les requêtes.");
  expect(probes).toBe(1);
});
