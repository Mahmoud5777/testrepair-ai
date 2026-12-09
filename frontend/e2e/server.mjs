import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

const repo = fileURLToPath(new URL("../../", import.meta.url));
const server = spawn(process.env.TESTREPAIR_PYTHON || "python", ["-m", "testrepair.api", "--port", "48175"], {
  cwd: repo, env: process.env, stdio: "inherit",
});
server.on("error", (error) => { console.error(error.message); process.exit(1); });
server.on("exit", (code) => process.exit(code ?? 1));
for (const signal of ["SIGINT", "SIGTERM"]) process.on(signal, () => server.kill(signal));
