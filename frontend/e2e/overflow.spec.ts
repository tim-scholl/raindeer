import { expect, test, type Page } from "@playwright/test";

import { expectNoOverflow, password, signInTo } from "./support";

// Task 10.14: every (app) screen at 360 px in ADR-0032's typeface. Headings and figures changed
// width, so nothing may reach past the viewport. The screens' look is their own task's.
const screens = [
  "/now",
  "/benefits",
  "/timeline",
  "/documents",
  "/what-if",
  "/drafts",
  "/your-file",
  "/settings",
  "/onboarding",
];

// The screens of one object, reached through the first link to one that a list shows.
const details = [
  /^\/documents\/[^/]+$/,
  /^\/decisions\/[^/]+$/,
  /^\/drafts\/[^/]+$/,
];

/** The screen with its data: its heading is there and no skeleton is left. */
async function loaded(page: Page) {
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.locator("main [data-slot=skeleton]")).toHaveCount(0);
}

test("no (app) screen reaches past a 360 px viewport", async ({ page }) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");
  test.setTimeout(180_000);
  await signInTo(page, "/now");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.setViewportSize({ width: 360, height: 780 });

  const links = new Set<string>();
  const visited: string[] = [];
  for (const path of screens)
    await test.step(path, async () => {
      await page.goto(path);
      await loaded(page);
      await expectNoOverflow(page);
      for (const href of await page
        .locator("main a[href^='/']")
        .evaluateAll((anchors) => anchors.map((a) => a.getAttribute("href")!)))
        links.add(href);
    });

  for (const pattern of details) {
    const path = [...links].find((href) => pattern.test(href));
    // The test user's file may hold no such object; the run says which it didn't see.
    if (!path) {
      test.info().annotations.push({
        type: "not visited",
        description: `no link matching ${pattern} in the test user's file`,
      });
      continue;
    }
    await test.step(path, async () => {
      await page.goto(path);
      await loaded(page);
      await expectNoOverflow(page);
    });
    visited.push(path.replace(/[^/]+$/, "[id]"));
  }
  // In the run's output, so it shows which screens of one object the file had.
  console.log(`no overflow at 360 px: ${[...screens, ...visited].join(", ")}`);
});
