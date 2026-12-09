import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig } from "@playwright/test";

const root = process.env.TESTREPAIR_E2E_ROOT ??= mkdtempSync(join(tmpdir(), "testrepair-e2e-"));
const apiURL = "http://127.0.0.1:48175";
const baseURL = "http://127.0.0.1:48173";

export default defineConfig({
  testDir: "e2e",
  workers: 1,
  timeout: 90_000,
  expect: { timeout: 20_000 },
  use: {
    baseURL, trace: "retain-on-failure", screenshot: "only-on-failure",
    channel: process.env.TESTREPAIR_BROWSER || undefined,
  },
  webServer: [
    {
      command: "node e2e/server.mjs",
      url: apiURL + "/healthz",
      env: {
        TESTREPAIR_CONFIG_DIR: join(root, "config"),
        TESTREPAIR_STORAGE_DIR: join(root, "store"),
        GIT_CEILING_DIRECTORIES: root,
        TESTREPAIR_PROVIDER_ORDER: "",
        GROQ_API_KEY: "", GEMINI_API_KEY: "", OPENROUTER_API_KEY: "", TESTREPAIR_API_KEY: "",
        TESTREPAIR_API_HOST: "127.0.0.1",
      },
      timeout: 45_000,
    },
    {
      command: "npm run preview -- --port 48173",
      url: baseURL,
      env: { TESTREPAIR_API_URL: apiURL },
      timeout: 45_000,
    },
  ],
});
