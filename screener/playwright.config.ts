import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "e2e",
  outputDir: "e2e/test-results",
  reporter: "list",
  use: { baseURL: "http://localhost:5273" },
  webServer: [
    {
      command: "uv run -m uvicorn screener.backend.main:app --port 8100",
      cwd: "..",
      url: "http://127.0.0.1:8100/api/health",
      reuseExistingServer: true,
    },
    {
      command: "npx vite dashboard --port 5273 --strictPort",
      url: "http://localhost:5273",
      reuseExistingServer: true,
    },
  ],
});
