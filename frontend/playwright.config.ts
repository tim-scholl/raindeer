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
  webServer: {
    // Logged to a file, which the test searches for tokens.
    // `exec`, not `pnpm dev`: pnpm starts Next in its own process group, which outlives the run.
    command: `mkdir -p test-results && exec node_modules/.bin/next dev -p 3100 > ${NEXT_LOG} 2>&1`,
    url: "http://localhost:3100/auth/error",
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
