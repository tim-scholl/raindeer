import { readFileSync } from "node:fs";

import { expect, test } from "@playwright/test";

import { NEXT_LOG } from "../playwright.config";

import { acceptDeal, password, signIn } from "./support";

// The landing page's h1 in any locale: after sign-out the page takes the user's language.
const LANDING = {
  level: 1,
  name: /^(Know what you're entitled to|Tiedä, mihin sinulla on oikeus|Vet vad du har rätt till)\.$/,
} as const;

const JWT = /eyJ[\w-]+\.[\w-]+/;

test("signs in through the BFF, calls the API through the proxy and signs out", async ({
  page,
  context,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");

  // The landing page (ADR-0030), its "Sign in" to Keycloak.
  await page.goto("/");
  await expect(page.getByRole("heading", LANDING)).toBeVisible();
  await page.getByRole("link", { name: "Sign in" }).first().click();
  await expect(page).toHaveURL(/localhost:8080\/realms\/raindeer\//);
  await signIn(page);

  // The deal screen comes first while onboarding isn't done (a seeded user skips it).
  await page.waitForURL(/\/(welcome|now)$/);
  if (page.url().endsWith("/welcome")) await acceptDeal(page, "/now");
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

  // Signed in, the landing page goes on to Now.
  await page.goto("/");
  await expect(page).toHaveURL(/\/now$/);

  // Sign out is in the user menu, still a form POST through the Origin check.
  await page.getByRole("button", { name: "Account" }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  // Without the ID token, Keycloak asks to confirm; sign-out ends on the landing page.
  await page.getByRole("button", { name: /log ?out/i }).click();
  await expect(page).toHaveURL("http://localhost:3100/");
  await expect(page.getByRole("heading", LANDING)).toBeVisible();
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
