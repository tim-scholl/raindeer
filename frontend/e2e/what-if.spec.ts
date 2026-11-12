import { execFileSync } from "node:child_process";

import { expect, test, type Page } from "@playwright/test";

import { api, expectNoSeriousViolations, password, signInTo } from "./support";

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
  await expect(result.locator("p.flex span.type-display").first()).toHaveCSS(
    "font-variant-numeric",
    "normal",
  );
  await check(page);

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
  await check(page);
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
  await check(page);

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
