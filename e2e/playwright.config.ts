import path from "node:path";
import { defineConfig, devices } from "@playwright/test";

const againstCompose = process.env.E2E_AGAINST_COMPOSE === "1";
const repoRoot = path.resolve(process.cwd(), "..");
const backendDir = path.join(repoRoot, "backend");
const frontendDir = path.join(repoRoot, "frontend");
const python =
  process.env.E2E_PYTHON || path.join(backendDir, ".venv", "bin", "python");

/**
 * Local runs boot the API and the Next dev server. Redis is pointed at a
 * closed port so the API's in-process fallback executes the PDF task.
 * CI sets E2E_AGAINST_COMPOSE=1 and talks to the docker compose stack instead,
 * where a real Celery worker consumes the job.
 */
export default defineConfig({
  testDir: "./tests",
  timeout: 90_000,
  expect: { timeout: 20_000 },
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL || "http://127.0.0.1:3000",
    trace: "on-first-retry",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: againstCompose
    ? undefined
    : [
        {
          command: `"${python}" -m uvicorn app.main:app --host 127.0.0.1 --port 8000`,
          cwd: backendDir,
          url: "http://127.0.0.1:8000/health",
          reuseExistingServer: !process.env.CI,
          timeout: 60_000,
          env: {
            DATABASE_URL: "sqlite:///./e2e.db",
            SECRET_KEY: "e2e-secret-key",
            OPENAI_API_KEY: "",
            CELERY_BROKER_URL: "redis://127.0.0.1:6399/15",
            CELERY_RESULT_BACKEND: "redis://127.0.0.1:6399/15",
            REDIS_URL: "redis://127.0.0.1:6399/15",
            ENVIRONMENT: "test",
            DEBUG: "false",
          },
        },
        {
          command: "npm run dev -- --hostname 127.0.0.1 --port 3000",
          cwd: frontendDir,
          url: "http://127.0.0.1:3000",
          reuseExistingServer: !process.env.CI,
          timeout: 120_000,
          env: {
            BACKEND_URL: "http://127.0.0.1:8000",
          },
        },
      ],
});
