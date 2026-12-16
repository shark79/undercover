import path from "node:path";
import { defineConfig } from "@playwright/test";

const backendPort = "8110";
const dashboardPort = "5283";
const agentPort = "8112";
const database = path.resolve("e2e", "test-results", "e2e.db");

export default defineConfig({
  testDir: "e2e",
  outputDir: "e2e/test-results",
  reporter: "list",
  workers: 1,
  use: {
    baseURL: `http://localhost:${dashboardPort}`,
    trace: "retain-on-failure",
  },
  webServer: [
    {
      command: "node e2e/agent-stand-in.ts",
      url: `http://127.0.0.1:${agentPort}/calls`,
      reuseExistingServer: false,
    },
    {
      command: `node e2e/reset-db.ts && uv run -m uvicorn backend.main:app --port ${backendPort}`,
      url: `http://127.0.0.1:${backendPort}/api/health`,
      reuseExistingServer: false,
      env: {
        RESUMESCREENER_DB: database,
        DATABASE_URL: "",
        RESUMESCREENER_AGENT: `http://127.0.0.1:${agentPort}`,
      },
    },
    {
      command: `npx vite dashboard --port ${dashboardPort} --strictPort`,
      url: `http://localhost:${dashboardPort}`,
      reuseExistingServer: false,
      env: { BACKEND_PORT: backendPort },
    },
  ],
});
