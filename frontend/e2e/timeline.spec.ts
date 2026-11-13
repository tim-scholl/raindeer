import { execFileSync } from "node:child_process";

import { expect, test, type Page } from "@playwright/test";

import {
  acceptDeal,
  api,
  expectNoOverflow,
  expectNoSeriousViolations,
  password,
  screenshotDir,
  signIn,
  signInTo,
} from "./support";

// `RAINDEER_SCREENSHOTS=1 just e2e timeline` also saves the task's screenshots (task 10.8).
const SCREENSHOTS = process.env.RAINDEER_SCREENSHOTS === "1";

const sizes = [
  { device: "desktop", width: 1280, height: 900 },
  { device: "mobile", width: 360, height: 780 },
] as const;

/** A screen at 1280 and 360 px in both themes: axe, no overflow on a phone, the screenshots if asked. */
async function checkScreen(page: Page, screen: string, heading: string) {
  for (const colorScheme of ["light", "dark"] as const)
    for (const { device, width, height } of sizes)
      await test.step(`${screen}, ${colorScheme}, ${width} px`, async () => {
        await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
        await page.setViewportSize({ width, height });
        await expect(
          page.getByRole("heading", { level: 1, name: heading }),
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
            path: `${screenshotDir}/10.8-${screen}-${device}-${colorScheme}.png`,
            animations: "disabled",
          });
        }
      });
  await page.emulateMedia({ colorScheme: "light", reducedMotion: null });
  await page.setViewportSize({ width: 1280, height: 720 });
}

const appeal = (page: Page) =>
  page
    .getByRole("list", { name: "Your timeline" })
    .getByRole("article")
    .filter({ has: page.getByRole("heading", { name: "Appeal" }) });

test("Aleksi's timeline: the past above today, his appeal tracked and dismissed from it", async ({
  page,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");
  test.setTimeout(180_000);

  // Aleksi's case file, as the demo's steps seed it (README, "Demo mode"), through the commands
  // with no model call; his found appeal deadline stays proposed. The Aleksi story
  // (`aleksi.spec.ts`) starts by deleting it again.
  execFileSync("just", ["seed", "aleksi", "--user", "aino.testi"], {
    cwd: "..",
    stdio: "pipe",
  });
  await signInTo(page, "/timeline");
  // The persona's file is in Finnish; the story reads in English, as the others do.
  const english = await api(page, "/v1/commands/update_preferences", {
    method: "POST",
    headers: {
      "content-type": "application/json",
      "idempotency-key": crypto.randomUUID(),
    },
    body: JSON.stringify({ locale: "en" }),
  });
  expect(english.status).toBe(200);
  await page.evaluate(() => {
    document.cookie = "raindeer_locale=en; path=/; samesite=lax";
  });
  await page.reload();

  // Today on the axis, the appeal below it.
  const axis = page.getByRole("list", { name: "Your timeline" });
  await expect(axis.locator("[aria-current='date']")).toContainText("Today");
  await expect(appeal(page)).toBeVisible();
  const rows = axis.locator("[data-timeline-item], [aria-current='date']");
  const order = await rows.evaluateAll((all) =>
    all.map((row) =>
      row.getAttribute("aria-current") === "date"
        ? "today"
        : row.getAttribute("data-timeline-item"),
    ),
  );
  const appealId = await appeal(page)
    .locator("xpath=ancestor::*[@data-timeline-item][1]")
    .getAttribute("data-timeline-item");
  expect(order.indexOf("today")).toBeLessThan(order.indexOf(appealId));

  // A dot on the strip leads to its entry, an earlier one shown first.
  const strip = page.getByRole("navigation", {
    name: "The months at a glance",
  });
  await strip
    .getByRole("link", { name: /^Documents: Rental agreement, / })
    .click();
  await expect(
    page.locator("[data-timeline-item]:focus").getByRole("heading", {
      name: "Rental agreement",
    }),
  ).toBeVisible();

  // Track the appeal from the timeline.
  await appeal(page).getByRole("button", { name: "Track deadline" }).click();
  await expect(
    appeal(page).getByRole("button", { name: "Mark done" }),
  ).toBeVisible();
  await expect(
    appeal(page).getByText("Tracked", { exact: true }),
  ).toBeVisible();
  await page.reload();
  await checkScreen(page, "timeline-aleksi", "Timeline");

  // The lane filter: decisions only, the strip with them.
  const lanes = page.getByRole("radiogroup", { name: "Show on the timeline" });
  await lanes.getByRole("radio", { name: /^Decisions / }).click();
  await expect(axis.getByRole("article")).toHaveCount(
    await strip.getByRole("link").count(),
  );
  await expect(appeal(page)).toHaveCount(0);
  await lanes.getByRole("radio", { name: /^All / }).click();

  // Now's "Coming up" shows the tracked appeal in the timeline's row, with its actions.
  await page.goto("/now");
  const comingUp = page.getByRole("region", { name: "Coming up" });
  await expect(
    comingUp.getByRole("heading", { level: 3, name: "Appeal" }),
  ).toBeVisible();
  await expect(
    comingUp.getByRole("button", { name: "Mark done" }),
  ).toBeVisible();
  await checkScreen(page, "now-aleksi", "Your situation now");
  await page.goto("/timeline");

  // Dismiss it from the timeline: it leaves, and its lane with it.
  await appeal(page).getByRole("button", { name: "Dismiss" }).click();
  await expect(appeal(page)).toHaveCount(0);
  await expect(
    lanes.getByRole("radio", { name: /^Your deadlines / }),
  ).toHaveCount(0);
});

test("an empty timeline says what will show there", async ({
  page,
  context,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");
  test.setTimeout(120_000);

  // An empty case file: delete what an earlier run left, then sign in again as a new user.
  await signInTo(page, "/timeline");
  const reset = await api(page, "/v1/commands/delete_account", {
    method: "POST",
    headers: {
      "content-type": "application/json",
      "idempotency-key": crypto.randomUUID(),
    },
    body: JSON.stringify({ confirm: true }),
  });
  expect(reset.status).toBe(200);
  await context.clearCookies();
  await page.goto("/timeline");
  await signIn(page);
  await page.waitForURL(/\/welcome$/);
  await acceptDeal(page, "/timeline");

  await expect(
    page.getByRole("heading", {
      level: 2,
      name: "Nothing on your timeline yet",
    }),
  ).toBeVisible();
  await expect(page.getByRole("list", { name: "Your timeline" })).toHaveCount(
    0,
  );
  await checkScreen(page, "timeline-empty", "Timeline");
});
