import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const target = process.env.TESTREPAIR_API_URL || "http://127.0.0.1:8000";
const proxy = Object.fromEntries(
  ["/api", "/healthz", "/docs", "/redoc", "/openapi.json"].map((path) => [path, { target, changeOrigin: false }]),
);

export default defineConfig({
  plugins: [react()],
  server: { proxy },
  preview: { proxy },
  test: { environment: "jsdom", include: ["src/**/*.test.tsx"] },
});
