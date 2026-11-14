import { execFileSync } from "node:child_process";
import { readFile } from "node:fs/promises";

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

// A golden document: the demo worker (`just demo-up`) replays its intake from the cassettes.
const PAYSLIP = "../evals/fixtures/documents/aleksi-payslip-2026-09.pdf";

// `RAINDEER_SCREENSHOTS=1 just e2e documents` also saves the task's screenshots (task 10.4).
const SCREENSHOTS = process.env.RAINDEER_SCREENSHOTS === "1";

const sizes = [
  { device: "desktop", width: 1280, height: 900 },
  { device: "mobile", width: 360, height: 780 },
] as const;

/** Documents at 1280 and 360 px in both themes: axe, no overflow on a phone, the screenshots if asked. */
async function checkDocuments(page: Page, variant: string) {
  for (const colorScheme of ["light", "dark"] as const)
    for (const { device, width, height } of sizes)
      await test.step(`${variant}, ${colorScheme}, ${width} px`, async () => {
        await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
        await page.setViewportSize({ width, height });
        await expect(
          page.getByRole("heading", { level: 1, name: "Documents" }),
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
            path: `${screenshotDir}/10.4-documents-${variant}-${device}-${colorScheme}.png`,
            animations: "disabled",
          });
        }
      });
  await page.emulateMedia({ colorScheme: "light", reducedMotion: null });
  await page.setViewportSize({ width: 1280, height: 720 });
}

/** Signs in from the documents list; a new user accepts the deal screen first. */
async function signInToDocuments(page: Page) {
  await page.goto("/documents");
  await signIn(page);
  await page.waitForURL(/\/(welcome|documents)$/);
  if (page.url().endsWith("/welcome")) await acceptDeal(page, "/documents");
  await expect(
    page.getByRole("heading", { level: 1, name: "Documents" }),
  ).toBeVisible();
}

/** Drops `path` on the page as a file dragged from the desktop would be. */
async function dropFile(page: Page, path: string) {
  const bytes = [...(await readFile(path))];
  const dataTransfer = await page.evaluateHandle((bytes) => {
    const transfer = new DataTransfer();
    transfer.items.add(
      new File([new Uint8Array(bytes)], "TEST.pdf", {
        type: "application/pdf",
      }),
    );
    return transfer;
  }, bytes);
  await page.dispatchEvent("main", "dragenter", { dataTransfer });
  await expect(page.getByText("Drop the file to add it")).toBeVisible();
  await page.dispatchEvent("main", "drop", { dataTransfer });
  await expect(page.getByText("Drop the file to add it")).toBeHidden();
}

test("an uploaded payslip goes through reading to its review, and the review confirms it", async ({
  page,
  context,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");
  test.setTimeout(180_000);

  // An empty case file: delete the test user's, then sign in again as a new user.
  await signInToDocuments(page);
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
  await signInToDocuments(page);

  // The empty list: the large drop box, no filter.
  await expect(
    page.getByRole("heading", { name: "No documents yet" }),
  ).toBeVisible();
  await expect(page.getByRole("radiogroup")).toBeHidden();
  await checkDocuments(page, "empty");

  // The payslip dropped on the page. The replayed reading can end before the checks do, so the
  // list is held at "being read" for them: the response is the real one, with its status set.
  await page.route("**/api/v1/documents", async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    for (const document of body.documents)
      Object.assign(document, { status: "parsing", type: "unclassified" });
    await route.fulfill({ response, json: body });
  });
  await dropFile(page, PAYSLIP);
  const top = page.getByRole("region", { name: "Needs you" });
  await expect(top.getByText("Being read")).toBeVisible();
  await expect(top.getByRole("link", { name: "New document" })).toBeVisible();
  await checkDocuments(page, "reading");
  await page.unroute("**/api/v1/documents");

  await top.getByRole("link", { name: /New document|payslip/ }).click();

  // The detail polls while intake reads the file.
  await expect(page.getByRole("heading", { name: "Your review" })).toBeVisible({
    timeout: 45_000,
  });
  const id = page.url().split("/").pop()!;
  await expect(
    page.getByRole("group", { name: "Earned income, gross" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Send the review" }).click();

  await expect(page.getByText("Review saved.")).toBeVisible();
  await expect(page.getByText("Reviewed")).toBeVisible();
  const detail = await api(page, `/v1/documents/${id}`);
  expect(detail.body.document.status).toBe("reviewed");
  expect(detail.body.facts.length).toBeGreaterThan(0);
  for (const fact of detail.body.facts) expect(fact.status).toBe("confirmed");

  // Back on the list: reviewed, it has left the top for its group.
  await page.getByRole("link", { name: "All documents" }).click();
  await expect(
    page
      .getByRole("region", { name: "Income" })
      .getByRole("link", { name: "payslip" }),
  ).toBeVisible();
  await expect(top).toBeHidden();
});

test("Aleksi's documents in groups, the types that aren't read stored, a filter by kind", async ({
  page,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");
  test.setTimeout(180_000);

  // Aleksi's case file, as the demo's steps seed it (README, "Demo mode"), through the commands
  // with no model call; the later specs empty it again.
  execFileSync("just", ["seed", "aleksi", "--user", "aino.testi"], {
    cwd: "..",
    stdio: "pipe",
  });
  await signInTo(page, "/documents");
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

  // Everything is reviewed or stored: nothing on top, the four kinds as groups.
  const filter = page.getByRole("radiogroup", { name: "Show documents" });
  await expect(filter).toBeVisible();
  await expect(page.getByRole("region", { name: "Needs you" })).toBeHidden();
  for (const kind of ["Decisions and letters", "Income", "Housing", "Expenses"])
    await expect(page.getByRole("region", { name: kind })).toBeVisible();

  // The letter and the receipt are stored, not failures, and offer no retry.
  const letters = page.getByRole("region", { name: "Decisions and letters" });
  await expect(
    letters
      .getByRole("listitem")
      .filter({ hasText: "employment services letter" }),
  ).toContainText("Stored, not read");
  await expect(
    page
      .getByRole("region", { name: "Expenses" })
      .getByRole("listitem")
      .filter({ hasText: "receipt" }),
  ).toContainText("Stored, not read");
  await expect(page.getByText("Couldn't be read")).toBeHidden();
  await expect(page.getByRole("button", { name: "Try again" })).toBeHidden();
  await checkDocuments(page, "aleksi");

  // The filter, by keyboard: Income alone, then all again.
  // Held as a person holds it: Radix checks the radio focus reaches while the arrow is down,
  // and moves the focus a tick after the key goes down.
  await filter.getByRole("radio", { checked: true }).focus();
  await page.keyboard.press("ArrowRight", { delay: 50 });
  await page.keyboard.press("ArrowRight", { delay: 50 });
  await expect(filter.getByRole("radio", { name: /^Income/ })).toBeChecked();
  await expect(page.getByRole("region", { name: "Income" })).toBeVisible();
  await expect(letters).toBeHidden();
  await filter.getByRole("radio", { name: /^All/ }).click();
  await expect(letters).toBeVisible();

  // A card opens its document.
  await letters
    .getByRole("link", { name: "employment services letter" })
    .click();
  await page.waitForURL(/\/documents\/[^/]+$/);
  await expect(page.getByText("Stored, not read")).toBeVisible();
  await expect(page.getByRole("button", { name: "Try again" })).toBeHidden();
});
