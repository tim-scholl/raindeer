import { readFile } from "node:fs/promises";

import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { acceptDeal, api, password, signIn } from "./support";

/** Signs in from `path`; a new user accepts the deal screen first. */
async function signInTo(page: Page, path: string) {
  await page.goto(path);
  await signIn(page);
  await page.waitForURL(new RegExp(`/(welcome|${path.slice(1)})$`));
  if (page.url().endsWith("/welcome")) await acceptDeal(page, path);
}

async function expectNoSeriousViolations(page: Page) {
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(
    violations
      .filter((v) => v.impact === "serious" || v.impact === "critical")
      .map((v) => v.id),
  ).toEqual([]);
}

test("the file downloads, and deleting it signs out to an empty file", async ({
  page,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");

  await signInTo(page, "/your-file");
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
  await expectNoSeriousViolations(page);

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
  // Signed out; without the ID token, Keycloak asks to confirm (as in sign-in.spec.ts).
  await page.getByRole("button", { name: /log ?out/i }).click();
  await expect(page.getByLabel(/username/i)).toBeVisible();

  await signIn(page);
  await page.waitForURL(/\/welcome$/);
  await acceptDeal(page, "/your-file");
  await expect(page.getByText(/^Your file is empty\./)).toBeVisible();
});
