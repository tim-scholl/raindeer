import { readFileSync } from "node:fs";
import { parseEnv } from "node:util";

import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

// Only this value from infra/compose/.env (as for `just token`); the rest stays out of the run.
function testUserPassword(): string | undefined {
  try {
    return parseEnv(readFileSync("../infra/compose/.env", "utf8"))
      .KEYCLOAK_TEST_USER_PASSWORD;
  } catch {
    return process.env.KEYCLOAK_TEST_USER_PASSWORD;
  }
}
export const password = testUserPassword();

/** Fills Keycloak's sign-in form as the test user. */
export async function signIn(page: Page) {
  await page.getByLabel(/username/i).fill("aino.testi");
  await page.getByLabel("Password", { exact: true }).fill(password!);
  await page.getByRole("button", { name: /sign in/i }).click();
}

/** A new user's deal screen, accepted after signing in: it leads to onboarding, then to `path`. */
export async function acceptDeal(page: Page, path: string) {
  await page.getByRole("button", { name: "Continue" }).click();
  await page.waitForURL(/\/onboarding$/);
  await page.goto(path);
}

/** A request to the API through the app's proxy, with the page's session. */
export const api = (page: Page, path: string, init?: RequestInit) =>
  page.evaluate(
    async ({ path, init }) => {
      const response = await fetch(`/api${path}`, init);
      return { status: response.status, body: await response.json() };
    },
    { path, init },
  );

/** Signs in from `path`; a new user accepts the deal screen first. */
export async function signInTo(page: Page, path: string) {
  await page.goto(path);
  await signIn(page);
  await page.waitForURL(new RegExp(`/(welcome|${path.slice(1)})$`));
  if (page.url().endsWith("/welcome")) await acceptDeal(page, path);
}

export async function expectNoSeriousViolations(page: Page) {
  // A sheet fading in has its colours half-mixed; axe would read the contrast mid-animation.
  await page.waitForFunction(
    () => document.getAnimations().every((a) => a.playState !== "running"),
    undefined,
    { timeout: 5_000 },
  );
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(
    violations
      .filter((v) => v.impact === "serious" || v.impact === "critical")
      // The elements too, so a failure says where.
      .map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(" | ")}`),
  ).toEqual([]);
}
