import { defineConfig, devices } from "@playwright/test";

// The local stack only (`just up`, `just api`): CI has no Keycloak. Next reads its own
// .env.local (.env.example).
export const NEXT_LOG = "test-results/next.log";

export default defineConfig({
  testDir: "e2e",
  // On a production build: playwright.pwa.config.ts.
  testIgnore: "pwa.spec.ts",
  timeout: 60_000,
  // One test user: documents.spec.ts deletes its case file, which another test can't share.
  workers: 1,
  use: {
    baseURL: "http://localhost:3100",
    locale: "en-FI",
    ...devices["Desktop Chrome"],
  },
  // The two stories once more with reduced motion throughout (ADR-0032; task 10.13a);
  // `--project=default` skips that run.
  projects: [
    { name: "default" },
    {
      name: "reduced-motion",
      testMatch: ["aleksi.spec.ts", "sign-up.spec.ts"],
      use: { reducedMotion: "reduce" },
    },
  ],
  webServer: {
    // Logged to a file, which the test searches for tokens.
    // `exec`, not `pnpm dev`: pnpm starts Next in its own process group, which outlives the run.
    command: `mkdir -p test-results && exec node_modules/.bin/next dev -p 3100 > ${NEXT_LOG} 2>&1`,
    url: "http://localhost:3100/auth/error",
    // `RAINDEER_E2E_REUSE_SERVER=1` runs against the frontend `just demo` started (task 9.4); Next
    // then logs to that recipe's file, so sign-in.spec.ts's log check doesn't apply.
    reuseExistingServer: process.env.RAINDEER_E2E_REUSE_SERVER === "1",
    timeout: 120_000,
  },
});
