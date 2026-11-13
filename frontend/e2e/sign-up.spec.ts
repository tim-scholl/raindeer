import { expect, test } from "@playwright/test";

import { answerOnboarding, api, check, checkScreen } from "./support";

// A golden Kela decision, its intake replayed on `just demo-up` (as in aleksi.spec.ts).
const DECISION =
  "../evals/fixtures/documents/aleksi-housing-allowance-revised.pdf";

// Self-registration (ADR-0030): a new, made-up account per run. The accounts stay in the local
// realm until it is recreated (docs/owner-checklist.md, task 10.10); their case files are deleted
// at the end. Run on `just demo-up`, which replays the document's reading.
// `RAINDEER_SCREENSHOTS=1 just e2e sign-up --project=default` also saves the setup's
// screenshots (task 10.12a).
test("signs up from the landing page: an account, the deal screen, onboarding, Now and a first document", async ({
  page,
}) => {
  test.setTimeout(300_000);
  const email = `signup-${crypto.randomUUID()}@example.com`;
  // A throwaway password for a throwaway account on the local stack.
  const secret = `Test-${crypto.randomUUID()}`;

  await page.goto("/");
  await check(page);
  await page.getByRole("link", { name: "Create an account" }).first().click();
  await expect(page).toHaveURL(/localhost:8080\/realms\/raindeer\//);
  await expect(
    page.getByRole("heading", { level: 1, name: "Create an account" }),
  ).toBeVisible();
  await expect(
    page.getByText(/This is a demonstration environment/),
  ).toBeVisible();
  await check(page);

  // The email address is the username: there is no username field.
  // By accessible name: the labels' text also holds the required mark ("Email *"), which is
  // hidden from assistive technology and so from the name.
  const field = (name: string) =>
    page.getByRole("textbox", { name, exact: true });
  await expect(field("Username")).toHaveCount(0);
  await field("Email").fill(email);
  await field("Password").fill(secret);
  await field("Confirm password").fill(secret);
  await field("First name").fill("Testi");
  await field("Last name").fill("Käyttäjä");
  await page.getByRole("button", { name: "Create account" }).click();

  // The callback registers the user with the API (ADR-0010); a new user meets the deal first.
  await page.waitForURL(/\/welcome$/);
  await expect(
    page.getByRole("heading", { level: 1, name: "Welcome to rAIndeer" }),
  ).toBeVisible();
  await expect(
    page
      .getByRole("list", { name: "Getting started" })
      .locator('[aria-current="step"]'),
  ).toContainText("Language and reading");
  await checkScreen(page, "welcome", "10.12a-welcome");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.waitForURL(/\/onboarding$/);

  // The setup's second step, a question on its card, then the last step's checklist.
  await expect(page.getByText(/^Question 1 of/)).toBeVisible();
  await checkScreen(page, "onboarding question", "10.12a-onboarding-question");
  await answerOnboarding(page);
  await expect(
    page.getByRole("heading", { level: 1, name: "Bring your documents" }),
  ).toBeVisible();
  await checkScreen(
    page,
    "onboarding checklist",
    "10.12a-onboarding-checklist",
  );

  // Now's guided start with the questions answered, then a first document added from its header.
  await page.getByRole("link", { name: "Now" }).click();
  const start = page.getByRole("region", { name: "Getting started" });
  await expect(start).toContainText("1 of 3 done");
  await check(page);
  await page.getByLabel("Add a document").setInputFiles(DECISION);
  const attention = page.getByRole("region", { name: "Needs your attention" });
  await expect(
    attention.getByText(/Waiting to be read|Being read/),
  ).toBeVisible();
  // Read before the case file goes, so no reading is left running on a deleted document.
  await expect(
    attention.getByRole("article", {
      name: "Check what was read: Kela decision",
    }),
  ).toBeVisible({ timeout: 45_000 });
  await expect(start).toContainText("2 of 3 done");
  await check(page);

  const deleted = await api(page, "/v1/commands/delete_account", {
    method: "POST",
    headers: {
      "content-type": "application/json",
      "idempotency-key": crypto.randomUUID(),
    },
    body: JSON.stringify({ confirm: true }),
  });
  expect(deleted.status).toBe(200);
});
