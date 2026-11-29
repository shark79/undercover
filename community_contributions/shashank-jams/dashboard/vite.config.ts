import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const backendPort = process.env.BACKEND_PORT ?? "8100";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5273,
    strictPort: true,
    proxy: { "/api": `http://127.0.0.1:${backendPort}` },
  },
  test: {
    environment: "jsdom",
    coverage: {
      include: ["src/**"],
      exclude: ["src/main.tsx"],
      thresholds: { statements: 80 },
    },
  },
});
