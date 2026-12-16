import path from "node:path";
import { defineConfig } from "@playwright/test";

const backendPort = "8110";
const dashboardPort = "5283";
const database = path.resolve("e2e", "test-results", "e2e.db");

export default defineConfig({
  testDir: "e2e",
  outputDir: "e2e/test-results",
  reporter: "list",
  workers: 1,
  use: { baseURL: `http://localhost:${dashboardPort}` },
  webServer: [
    {
      command: `node e2e/reset-db.ts && uv run -m uvicorn backend.main:app --port ${backendPort}`,
      url: `http://127.0.0.1:${backendPort}/api/health`,
      reuseExistingServer: false,
      env: { RESUMESCREENER_DB: database, DATABASE_URL: "" },
    },
    {
      command: `npx vite dashboard --port ${dashboardPort} --strictPort`,
      url: `http://localhost:${dashboardPort}`,
      reuseExistingServer: false,
      env: { BACKEND_PORT: backendPort },
    },
  ],
});
