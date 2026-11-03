import { expect, test, type Page } from "@playwright/test";

import { acceptDeal, password, signIn } from "./support";

// A golden document: the demo worker (`just demo-up`) replays its intake from the cassettes.
const PAYSLIP = "../evals/fixtures/documents/aleksi-payslip-2026-09.pdf";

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

const api = (page: Page, path: string, init?: RequestInit) =>
  page.evaluate(
    async ({ path, init }) => {
      const response = await fetch(`/api${path}`, init);
      return { status: response.status, body: await response.json() };
    },
    { path, init },
  );

test("an uploaded payslip goes through reading to its review, and the review confirms it", async ({
  page,
  context,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");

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

  await page.getByLabel("Choose a file").setInputFiles(PAYSLIP);
  await expect(page.getByText(/Waiting to be read|Being read/)).toBeVisible();
  await page.getByRole("link", { name: /New document|payslip/ }).click();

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
});
