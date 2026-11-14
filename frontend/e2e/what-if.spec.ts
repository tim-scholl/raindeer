import { execFileSync } from "node:child_process";

import { expect, test, type Page } from "@playwright/test";

import {
  acceptDeal,
  api,
  expectNoSeriousViolations,
  password,
  screenshotDir,
  signIn,
  signInTo,
} from "./support";

// The demo instant (`just demo-up`, ADR-0027). The browser's clock is set to it too: the What if
// form offers months from the browser's today, the API reckons them from its own.
const DEMO_NOW = new Date("2026-10-05T09:00:00+03:00");
const START_MONTH = "2026-10-01";

/**
 * No element extends past a 360 px viewport; a failure names the elements. The result's month
 * tables scroll sideways in their own focusable box (tables are exempt from reflow, WCAG 1.4.10),
 * so what is inside such a box doesn't count.
 */
async function expectNoOverflow(page: Page) {
  const overflowing = await page.evaluate(() => {
    const scrolls = (e: Element) =>
      ["auto", "scroll"].includes(getComputedStyle(e).overflowX);
    const insideScroller = (e: Element) => {
      for (let p = e.parentElement; p; p = p.parentElement)
        if (scrolls(p)) return true;
      return false;
    };
    return [...document.querySelectorAll("body *")]
      .filter((e) => e.getBoundingClientRect().right > innerWidth)
      .filter((e) => !insideScroller(e))
      .map((e) => `${e.tagName.toLowerCase()}.${e.getAttribute("class")}`);
  });
  expect(overflowing).toEqual([]);
}

/** axe at desktop and phone width, and no horizontal scrolling at 360 px (as aleksi.spec.ts). */
async function check(page: Page) {
  await expectNoSeriousViolations(page);
  await page.setViewportSize({ width: 360, height: 780 });
  await expectNoSeriousViolations(page);
  await expectNoOverflow(page);
  await page.setViewportSize({ width: 1280, height: 720 });
}

// `RAINDEER_SCREENSHOTS=1 just e2e what-if` also saves the task's screenshots (task 10.11a).
const SCREENSHOTS = process.env.RAINDEER_SCREENSHOTS === "1";

const sizes = [
  { device: "desktop", width: 1280, height: 900 },
  { device: "mobile", width: 360, height: 780 },
] as const;

/**
 * A screen at 1280 and 360 px in both themes with reduced motion (the screen rule): axe, no
 * overflow on a phone, and the screenshots if asked.
 */
async function checkScreen(
  page: Page,
  screen: "benefits" | "what-if",
  title: string,
  variant: string,
) {
  for (const colorScheme of ["light", "dark"] as const)
    for (const { device, width, height } of sizes)
      await test.step(`${screen} ${variant}, ${colorScheme}, ${width} px`, async () => {
        await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
        await page.setViewportSize({ width, height });
        await expect(
          page.getByRole("heading", { level: 1, name: title }),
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
            path: `${screenshotDir}/10.11a-${screen}-${variant}-${device}-${colorScheme}.png`,
            animations: "disabled",
          });
        }
      });
  await page.emulateMedia({ colorScheme: "light", reducedMotion: null });
  await page.setViewportSize({ width: 1280, height: 720 });
}

test("Benefits and What if with an empty file", async ({ page, context }) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");
  test.setTimeout(120_000);

  // An empty case file: delete what an earlier run left, then sign in again as a new user. Before
  // the story below, which seeds Aleksi's file.
  await signInTo(page, "/benefits");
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
  await page.goto("/benefits");
  await signIn(page);
  await page.waitForURL(/\/welcome$/);
  await acceptDeal(page, "/benefits");

  await expect(
    page.getByRole("heading", { level: 2, name: "No benefits to show yet" }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Go to Documents" }),
  ).toHaveAttribute("href", "/documents");
  await checkScreen(page, "benefits", "Your benefits", "empty");

  // What if offers the types; nothing is saved yet.
  await page.getByRole("link", { name: "What if" }).click();
  await expect(
    page.getByRole("button", { name: /^I take a job/ }),
  ).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Saved scenarios" }),
  ).toHaveCount(0);
  await checkScreen(page, "what-if", "What if", "empty");
});

test("What if: take a job, save, confirm; then Benefits and Now", async ({
  page,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");
  test.setTimeout(180_000);

  // Aleksi's case file, as the demo's steps seed it (README, "Demo mode"): the seed replaces the
  // test user's file through the commands, with no model call, and recomputes his benefits.
  // Here, not before `just demo-up`, so the spec runs after the others, which empty the file.
  execFileSync("just", ["seed", "aleksi", "--user", "aino.testi"], {
    cwd: "..",
    stdio: "pipe",
  });

  await page.clock.setFixedTime(DEMO_NOW);
  await signInTo(page, "/what-if");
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
  // The page renders in the cookie's locale, which sign-in set from the file (src/i18n/locale.ts).
  await page.evaluate(() => {
    document.cookie = "raindeer_locale=en; path=/; samesite=lax";
  });
  await page.reload();
  await expect(
    page.getByRole("heading", { level: 1, name: "What if" }),
  ).toBeVisible();

  // The form of "take a job", generated from the catalog's spec.
  await page.getByRole("button", { name: /^I take a job/ }).click();
  const form = page.getByRole("form", { name: "I take a job" });
  await expect(form).toBeVisible();
  await check(page);

  await form.getByRole("textbox", { name: "Gross pay per month" }).fill("2500");
  await form
    .getByRole("group", { name: "Working time" })
    .getByRole("radio", { name: "Full time" })
    .check();
  await form
    .getByRole("combobox", { name: "Start month" })
    .selectOption(START_MONTH);
  await form
    .getByRole("group", { name: "How long" })
    .getByRole("radio", { name: "Three months" })
    .check();
  await form
    .getByRole("group", { name: "Does this job replace your current job?" })
    .getByRole("radio", { name: "Yes" })
    .check();

  // The result as the preview computed it; saving waits for the current answers' result.
  const save = form.getByRole("button", { name: "Save this scenario" });
  await expect(save).toBeEnabled({ timeout: 15_000 });
  const result = page.getByRole("region", { name: "Result" });
  await expect(result).toBeVisible();
  await expect(
    result.getByText("Change in your wages and benefits, before tax"),
  ).toBeVisible();
  // Tabular figures in the month tables only, not in the headline (task 10.1).
  await expect(result.locator("table").first()).toHaveCSS(
    "font-variant-numeric",
    "tabular-nums",
  );
  await expect(result.locator('[data-slot="stat-tile"] dd').first()).toHaveCSS(
    "font-variant-numeric",
    "normal",
  );
  await checkScreen(page, "what-if", "What if", "result");

  await save.click();
  await expect(
    page.getByText(
      "Saved. You can come back to it from the list on this page.",
    ),
  ).toBeVisible();

  // The saved list, then the scenario opened from it.
  await page.getByRole("button", { name: "Back to What if" }).click();
  const saved = page.getByRole("region", { name: "Saved scenarios" });
  await expect(saved).toBeVisible();
  await checkScreen(page, "what-if", "What if", "saved");
  await saved
    .getByRole("button", { name: /^I take a job.*Saved/ })
    .first()
    .click();
  await expect(
    page.getByRole("heading", { level: 2, name: "I take a job" }),
  ).toBeFocused();

  // The confirmation lists the facts it adds; the job starts this month, so it is accepted.
  await page.getByRole("button", { name: "It has happened: confirm" }).click();
  const dialog = page.getByRole("dialog", { name: "Confirm this change?" });
  await expect(dialog).toBeVisible();
  await expect(
    dialog.getByText("Earned income", { exact: false }),
  ).toBeVisible();
  await check(page);
  await dialog.getByRole("button", { name: "Confirm", exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect(
    page.getByText(/^Confirmed\. The facts below are in your file/),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "It has happened: confirm" }),
  ).toHaveCount(0);
  await checkScreen(page, "what-if", "What if", "confirmed");

  // Benefits, with how one was calculated opened. Every amount is the engine's (ADR-0028).
  await page.getByRole("link", { name: "Benefits" }).click();
  await expect(
    page.getByRole("heading", { level: 1, name: "Your benefits" }),
  ).toBeVisible();
  // The rule values are synced (`just corpus-sync --parameters`).
  await expect(
    page.getByText("We don't have the rule values for this month"),
  ).toHaveCount(0);
  const trace = page
    .getByRole("button", { name: "How this was calculated" })
    .first();
  await trace.click();
  await expect(trace).toHaveAttribute("aria-expanded", "true");
  await checkScreen(page, "benefits", "Your benefits", "aleksi");

  // Now, with the cards of a decision our calculation doesn't reproduce.
  await page.getByRole("link", { name: "Now" }).click();
  await expect(
    page
      .getByRole("heading", {
        level: 3,
        name: /^Our calculation differs from the decision: /,
      })
      .first(),
  ).toBeVisible();
  await check(page);
});
