import { expect, test, type Page } from "@playwright/test";

import {
  acceptDeal,
  answerOnboarding,
  api,
  expectNoOverflow,
  expectNoSeriousViolations,
  password,
  screenshotDir,
  signIn,
} from "./support";

// Aleksi's golden Kela decision: the demo worker (`just demo-up`) replays its intake.
const DECISION =
  "../evals/fixtures/documents/aleksi-housing-allowance-revised.pdf";

// `RAINDEER_SCREENSHOTS=1 just e2e now` also saves the task's screenshots (task 10.3).
const SCREENSHOTS = process.env.RAINDEER_SCREENSHOTS === "1";

const sizes = [
  { device: "desktop", width: 1280, height: 900 },
  { device: "mobile", width: 360, height: 780 },
] as const;

/** Now at 1280 and 360 px in both themes: axe, no overflow on a phone, the screenshots if asked. */
async function checkNow(page: Page, variant: string) {
  for (const colorScheme of ["light", "dark"] as const)
    for (const { device, width, height } of sizes)
      await test.step(`${variant}, ${colorScheme}, ${width} px`, async () => {
        await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
        await page.setViewportSize({ width, height });
        await expect(
          page.getByRole("heading", { level: 1, name: "Your situation now" }),
        ).toBeVisible();
        await expectNoSeriousViolations(page);
        if (device === "mobile") await expectNoOverflow(page);
        if (SCREENSHOTS) {
          // The whole page in one viewport, so the fixed side bar and mobile bar sit where they do.
          const full = await page.evaluate(
            () => document.documentElement.scrollHeight,
          );
          await page.setViewportSize({ width, height: Math.max(height, full) });
          await page.screenshot({
            path: `${screenshotDir}/10.3-now-${variant}-${device}-${colorScheme}.png`,
            animations: "disabled",
          });
        }
      });
  await page.emulateMedia({ colorScheme: "light", reducedMotion: null });
  await page.setViewportSize({ width: 1280, height: 720 });
}

test("Now leads a new file through the first steps, and a document uploaded there through its reading", async ({
  page,
  context,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");
  test.setTimeout(300_000);
  const start = page.getByRole("region", { name: "Getting started" });
  const attention = page.getByRole("region", { name: "Needs your attention" });

  // An empty case file: delete the test user's, then sign in again as a new user.
  await page.goto("/now");
  await signIn(page);
  await page.waitForURL(/\/(welcome|now)$/);
  if (page.url().endsWith("/welcome")) await acceptDeal(page, "/now");
  const deleted = await api(page, "/v1/commands/delete_account", {
    method: "POST",
    headers: {
      "content-type": "application/json",
      "idempotency-key": crypto.randomUUID(),
    },
    body: JSON.stringify({ confirm: true }),
  });
  expect(deleted.status).toBe(200);
  await context.clearCookies();
  await page.goto("/now");
  await signIn(page);
  await page.waitForURL(/\/welcome$/);
  await acceptDeal(page, "/now");

  // The empty file: the guided start alone.
  await expect(start).toContainText("0 of 3 done");
  await expect(attention).toBeHidden();
  await checkNow(page, "empty");

  // Half-started: the questions answered, no document yet.
  await start.getByRole("link", { name: "Answer the questions" }).click();
  await page.waitForURL(/\/onboarding$/);
  await answerOnboarding(page);
  await page.getByRole("link", { name: "Now" }).click();
  await expect(start).toContainText("1 of 3 done");
  await checkNow(page, "started");

  // A document added from Now's header: in the list while it is read, then as its review.
  await page.getByLabel("Add a document").setInputFiles(DECISION);
  await expect(
    attention.getByText(/Waiting to be read|Being read/),
  ).toBeVisible();
  await expect(
    attention.getByRole("article", {
      name: "Check what was read: Kela decision",
    }),
  ).toBeVisible({ timeout: 45_000 });
  await expect(start).toContainText("2 of 3 done");

  // Its review, then back on Now with Aleksi's file: the steps done, the deadline found.
  await start.getByRole("link", { name: "Check the document" }).click();
  await page.waitForURL(/\/documents\/[^/]+$/);
  await page.getByRole("button", { name: "Send the review" }).click();
  await expect(page.getByText("Reviewed", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Now" }).click();
  const found = attention.getByRole("heading", {
    level: 3,
    name: /^Deadline found: /,
  });
  await expect(found).toBeVisible();
  // The finished start shows once more, its last step's moment with it, then not again (10.15).
  await expect(start).toContainText("3 of 3 done");
  await page.reload();
  await expect(found).toBeVisible();
  await expect(start).toBeHidden();
  await checkNow(page, "aleksi");
});
