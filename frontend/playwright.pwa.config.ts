import { defineConfig } from "@playwright/test";

import base, { NEXT_LOG } from "./playwright.config";

// The service worker exists only in a production build: `pnpm exec playwright test -c
// playwright.pwa.config.ts`, with the local stack up as for the other specs.
export default defineConfig({
  ...base,
  testIgnore: undefined,
  testMatch: "pwa.spec.ts",
  // The base's reduced-motion project would bring its stories along.
  projects: undefined,
  webServer: {
    ...base.webServer,
    command: `mkdir -p test-results && pnpm build && exec node_modules/.bin/next start -p 3100 > ${NEXT_LOG} 2>&1`,
    timeout: 600_000,
  },
});
