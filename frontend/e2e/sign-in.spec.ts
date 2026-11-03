import { readFileSync } from "node:fs";
import { parseEnv } from "node:util";

import { expect, test, type Page } from "@playwright/test";

import { NEXT_LOG } from "../playwright.config";

const JWT = /eyJ[\w-]+\.[\w-]+/;
// Only this value from infra/compose/.env (as for `just token`); the rest stays out of the run.
function testUserPassword(): string | undefined {
  try {
    return parseEnv(readFileSync("../infra/compose/.env", "utf8"))
      .KEYCLOAK_TEST_USER_PASSWORD;
  } catch {
    return process.env.KEYCLOAK_TEST_USER_PASSWORD;
  }
}
const password = testUserPassword();

async function signIn(page: Page) {
  await page.getByLabel(/username/i).fill("aino.testi");
  await page.getByLabel("Password", { exact: true }).fill(password!);
  await page.getByRole("button", { name: /sign in/i }).click();
}

test("signs in through the BFF, calls the API through the proxy and signs out", async ({
  page,
  context,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");

  await page.goto("/now");
  await expect(page).toHaveURL(/localhost:8080\/realms\/raindeer\//);
  await signIn(page);

  // The deal screen comes first while onboarding isn't done (a seeded user skips it).
  await page.waitForURL(/\/(welcome|now)$/);
  if (page.url().endsWith("/welcome"))
    await page.getByRole("link", { name: "Continue" }).click();
  await expect(
    page.getByRole("heading", { level: 1, name: "Now" }),
  ).toBeVisible();

  const status = await page.evaluate(() =>
    fetch("/api/v1/now").then((response) => response.status),
  );
  expect(status).toBe(200);

  // No token reaches browser JavaScript.
  const session = (await context.cookies()).find(
    (cookie) => cookie.name === "raindeer_session",
  );
  expect(session?.httpOnly).toBe(true);
  expect(session?.sameSite).toBe("Lax");
  // One cookie holds the session; ADR-0026 splits it only past 4 KB.
  console.log(`session cookie: ${session?.value.length} bytes`);
  expect(session!.value.length).toBeLessThan(4000);
  expect(await page.evaluate(() => document.cookie)).not.toContain(
    "raindeer_session",
  );
  expect(await page.content()).not.toMatch(JWT);

  await page.getByRole("button", { name: "Sign out" }).click();
  // Without the ID token, Keycloak asks to confirm.
  await page.getByRole("button", { name: /log ?out/i }).click();
  await expect(page.getByLabel(/username/i)).toBeVisible();
  expect(
    (await context.cookies()).some(
      (cookie) => cookie.name === "raindeer_session",
    ),
  ).toBe(false);

  // A second visit asks to sign in again.
  await page.goto("/now");
  await expect(page).toHaveURL(/localhost:8080\/realms\/raindeer\//);
  await expect(page.getByLabel(/username/i)).toBeVisible();

  expect(readFileSync(NEXT_LOG, "utf8")).not.toMatch(JWT);
});
