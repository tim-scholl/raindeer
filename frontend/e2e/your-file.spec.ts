import { execFileSync } from "node:child_process";
import { readFile } from "node:fs/promises";

import { expect, test, type Page } from "@playwright/test";

import {
  acceptDeal,
  api,
  expectNoOverflow,
  expectNoSeriousViolations,
  password,
  signIn,
  signInTo,
} from "./support";

// A golden payslip: the demo worker (`just demo-up`) replays its intake from the cassettes.
const PAYSLIP = "../evals/fixtures/documents/aleksi-payslip-2026-09.pdf";

// `RAINDEER_SCREENSHOTS=1 just e2e your-file` also saves the task's screenshots (task 10.6).
const SCREENSHOTS = process.env.RAINDEER_SCREENSHOTS === "1";

const sizes = [
  { device: "desktop", width: 1280, height: 900 },
  { device: "mobile", width: 360, height: 780 },
] as const;

/** Your file at 1280 and 360 px in both themes: axe, no overflow on a phone, the screenshots if asked. */
async function checkFile(page: Page, variant: string) {
  for (const colorScheme of ["light", "dark"] as const)
    for (const { device, width, height } of sizes)
      await test.step(`${variant}, ${colorScheme}, ${width} px`, async () => {
        await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
        await page.setViewportSize({ width, height });
        await expect(
          page.getByRole("heading", { level: 1, name: "Your file" }),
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
            path: `../docs/tasks/screenshots/10.6-your-file-${variant}-${device}-${colorScheme}.png`,
            animations: "disabled",
          });
        }
      });
  await page.emulateMedia({ colorScheme: "light", reducedMotion: null });
  await page.setViewportSize({ width: 1280, height: 720 });
}

test("values to check, the file downloads, and deleting it signs out to an empty file", async ({
  page,
  context,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");
  test.setTimeout(180_000);

  // An empty case file: delete what an earlier run left, then sign in again as a new user.
  await signInTo(page, "/your-file");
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
  await page.goto("/your-file");
  await signIn(page);
  await page.waitForURL(/\/welcome$/);
  await acceptDeal(page, "/your-file");

  // A value of the user's own, so the empty file after the deletion is the deletion's.
  const answered = await api(page, "/v1/commands/answer_onboarding", {
    method: "POST",
    headers: {
      "content-type": "application/json",
      "idempotency-key": crypto.randomUUID(),
    },
    body: JSON.stringify({
      answers: [
        { key: "household.adults", value: { type: "integer", value: 1 } },
      ],
    }),
  });
  expect(answered.status).toBe(200);
  await page.reload();
  await expect(
    page.getByRole("listitem", { name: "Adults in the household" }),
  ).toBeVisible();

  // A payslip read by the replayed intake: its values wait for the user, on top of their card.
  await page.goto("/documents");
  await page.getByLabel("Choose a file").setInputFiles(PAYSLIP);
  await expect(page.getByText(/Waiting to be read|Being read/)).toBeVisible();
  await page.goto("/your-file");
  const income = page.getByRole("listitem", { name: "Earned income, gross" });
  await expect(async () => {
    await page.reload();
    await expect(income.getByText("To check")).toBeVisible({
      timeout: 2_000,
    });
  }).toPass({ timeout: 45_000 });
  // One month on record: a value with its period, no table of one.
  await expect(income.getByRole("table")).toBeHidden();
  await expect(income.getByRole("button", { name: "Confirm" })).toBeVisible();
  await checkFile(page, "to-check");

  await page.goto("/settings");
  await expect(
    page.getByRole("heading", { level: 1, name: "Settings" }),
  ).toBeVisible();
  await expectNoSeriousViolations(page);

  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download your file" }).click();
  const file = await download;
  expect(file.suggestedFilename()).toBe("raindeer-case-file.json");
  const bundle = JSON.parse(await readFile(await file.path(), "utf8"));
  expect(JSON.stringify(bundle)).toContain("household.adults");

  await page.getByLabel("Type DELETE to confirm").fill("DELETE");
  await page.getByRole("button", { name: "Delete my file" }).click();
  // Signed out; without the ID token, Keycloak asks to confirm (as in sign-in.spec.ts). The
  // deletion ends on the landing page (ADR-0030), where signing in starts again.
  await page.getByRole("button", { name: /log ?out/i }).click();
  await expect(page).toHaveURL("http://localhost:3100/");
  await page.getByRole("link", { name: "Sign in" }).first().click();
  await signIn(page);
  await page.waitForURL(/\/welcome$/);
  await acceptDeal(page, "/your-file");
  await expect(
    page.getByRole("heading", { level: 2, name: "Your file is empty" }),
  ).toBeVisible();
  await checkFile(page, "empty");
});

test("Aleksi's file: categories side by side, earned income as one row with its months", async ({
  page,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");
  test.setTimeout(180_000);

  // Aleksi's case file, as the demo's steps seed it (README, "Demo mode"), through the commands
  // with no model call; the Aleksi story (`aleksi.spec.ts`) starts by deleting it again.
  execFileSync("just", ["seed", "aleksi", "--user", "aino.testi"], {
    cwd: "..",
    stdio: "pipe",
  });
  await signInTo(page, "/your-file");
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

  // The header says what the file holds; a card per category.
  await expect(page.getByText("Values in your file")).toBeVisible();
  await expect(
    page.getByRole("list", { name: "Where the values come from" }),
  ).toContainText("From a document");
  for (const category of ["Household", "Housing", "Income"])
    await expect(page.getByRole("region", { name: category })).toBeVisible();

  // Earned income, recorded month by month, is one row; its months open by keyboard.
  const income = page.getByRole("listitem", { name: "Earned income, gross" });
  await expect(income).toHaveCount(1);
  const toggle = income.getByRole("button", { name: /^Show the months/ });
  await toggle.focus();
  await page.keyboard.press("Enter");
  const months = income.getByRole("table", {
    name: "Earned income, gross by month",
  });
  await expect(months).toBeVisible();
  // A row per month, each correctable.
  expect(await months.getByRole("row").count()).toBeGreaterThan(2);
  await expect(
    months.getByRole("button", { name: /^Correct Earned income, gross, / }),
  ).toHaveCount((await months.getByRole("row").count()) - 1);
  await checkFile(page, "aleksi");

  // A month's correction opens in its row and closes again, the focus back on its button.
  const correct = months
    .getByRole("button", { name: /^Correct Earned income, gross, / })
    .first();
  const name = await correct.getAttribute("aria-label");
  await correct.click();
  await expect(months.getByRole("textbox")).toBeFocused();
  await months.getByRole("button", { name: "Cancel" }).click();
  await expect(months.getByRole("button", { name: name! })).toBeFocused();

  // A value opens where it comes from.
  await income
    .getByRole("button", { name: /Show where this comes from$/ })
    .first()
    .click();
  await expect(
    page.getByRole("dialog", { name: "Where this comes from" }),
  ).toBeVisible();
});
