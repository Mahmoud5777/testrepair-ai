import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

const repo = fileURLToPath(new URL("../../", import.meta.url));
const env = { ...process.env };
for (const name of [
  "GROQ_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY", "TESTREPAIR_API_KEY",
  "TESTREPAIR_PROVIDER_ORDER", "TESTREPAIR_GROQ_MODEL", "TESTREPAIR_GROQ_FREE_TIER_CONFIRMED",
]) delete env[name];

const server = spawn(process.env.TESTREPAIR_PYTHON || "python", ["-m", "testrepair.api", "--port", "48175"], {
  cwd: repo, env, stdio: "inherit",
});
server.on("error", (error) => { console.error(error.message); process.exit(1); });
server.on("exit", (code) => process.exit(code ?? 1));
for (const signal of ["SIGINT", "SIGTERM"]) process.on(signal, () => server.kill(signal));
