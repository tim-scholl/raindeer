import { expect, test, type Page } from "@playwright/test";

import { api, password, signIn } from "./support";

/**
 * The demo users beside `aino.testi` (task 9.8), as `just demo` and `just demo-reset` seed them:
 * `eero.testi` with Aleksi's file after months of use (`evals/personas/late/aleksi.yaml`), the
 * demo's third stage, and `anna.testi` with Jari's, who receives social assistance. Run against
 * the demo: `RAINDEER_E2E_REUSE_SERVER=1 just e2e late-stage --project=default`.
 *
 * The checks only read: no command and no agent request reaches the API, so the files stay as
 * seeded and nothing is sent to a model.
 */

const main = (page: Page) => page.getByRole("main");

/** Every request to the API other than a read, recorded from here on. */
function writesTo(page: Page): string[] {
  const writes: string[] = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (request.method() !== "GET" && path.startsWith("/api/"))
      writes.push(`${request.method()} ${path}`);
  });
  return writes;
}

/** A file in use: sign-in goes straight to Now, past the deal screen and onboarding. */
async function signInAs(page: Page, email: string) {
  await page.goto("/");
  await page.getByRole("link", { name: "Sign in" }).first().click();
  await signIn(page, email);
  await page.waitForURL(/\/now$/);
}

async function open(page: Page, path: string, heading: string | RegExp) {
  await page.goto(path);
  await expect(
    page.getByRole("heading", { level: 1, name: heading }),
  ).toBeVisible();
}

test("Eero's file in use for months: Now, Timeline, Benefits, What if, Drafts and Your file", async ({
  page,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");
  test.setTimeout(120_000);
  const posted = writesTo(page);
  await signInAs(page, "eero.testi@example.com");

  await test.step("Now", async () => {
    await expect(main(page).getByText("Needs your attention")).toBeVisible();
    // The income mismatch the story shows is answered: he accepted it and reported the change.
    await expect(
      main(page).getByText("Your income doesn't match the decision"),
    ).toHaveCount(0);
    await expect(main(page).getByText("Data request")).toBeVisible();
    await expect(main(page).getByText("Latest documents")).toBeVisible();
  });

  await test.step("Timeline", async () => {
    await open(page, "/timeline", "Timeline");
    const axis = page.getByRole("list", { name: "Your timeline" });
    const appeal = axis
      .getByRole("article")
      .filter({ has: page.getByRole("heading", { name: "Appeal" }) });
    await expect(appeal).toContainText("Done");
    // Months of entries: the earlier ones behind a button.
    await expect(
      main(page).getByRole("button", { name: /^Show \d+ earlier entries$/ }),
    ).toBeVisible();
  });

  await test.step("Benefits", async () => {
    await open(page, "/benefits", "Your benefits");
    await expect(main(page).getByText("General support").first()).toBeVisible();
    await expect(
      main(page).getByText("Housing allowance").first(),
    ).toBeVisible();
  });

  await test.step("What if, the saved scenarios", async () => {
    await open(page, "/what-if", "What if");
    const saved = page.getByRole("region", { name: "Saved scenarios" });
    await expect(saved.getByRole("listitem")).toHaveCount(2);
    for (const name of ["I take a job", "I move or my rent changes"])
      await expect(
        saved.getByRole("button", { name: new RegExp(`^${name} Saved`) }),
      ).toBeVisible();
  });

  await test.step("Drafts in two states, three drafts", async () => {
    await open(page, "/drafts", "Drafts and requests");
    // Drafts grouped by status, each one a link named after its type.
    for (const [type, status] of [
      ["Appeal", "Submitted"],
      ["Change report", "Submitted"],
      ["Data request", "Draft"],
    ])
      await expect(
        main(page)
          .getByRole("region", { name: status, exact: true })
          .getByRole("link", { name: type, exact: true }),
      ).toBeVisible();
  });

  await test.step("Your file", async () => {
    await open(page, "/your-file", "Your file");
    await expect(
      main(page).getByText("Nothing is waiting for you"),
    ).toBeVisible();
    await expect(main(page).getByText("Dental care")).toBeVisible();
  });

  expect(posted).toEqual([]);
});

test("Anna's file, Jari's: social assistance paid, a possible housing allowance, a deadline coming up", async ({
  page,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");
  test.setTimeout(120_000);
  const posted = writesTo(page);
  await signInAs(page, "anna.testi@example.com");

  await test.step("Now", async () => {
    await expect(
      main(page).getByText("You may be entitled to housing allowance"),
    ).toBeVisible();
    await expect(main(page).getByText("Coming up")).toBeVisible();
    await expect(
      main(page).getByText("Reconsideration request").first(),
    ).toBeVisible();
  });

  await test.step("Benefits", async () => {
    await open(page, "/benefits", "Your benefits");
    // The benefit's name capitalised by CSS: matched without regard to case.
    await expect(
      main(page).getByRole("heading", { level: 2, name: "Social assistance" }),
    ).toBeVisible();
    // The statuses as the page reads them: paid from his decision, the others not.
    const benefits = await api(page, "/v1/benefits");
    expect(benefits.status).toBe(200);
    const status = Object.fromEntries(
      (
        benefits.body.benefits as { benefit_code: string; status: string }[]
      ).map((b) => [b.benefit_code, b.status]),
    );
    expect(status).toEqual({
      toimeentulotuki: "paid",
      housing_allowance: "maybe_eligible",
      yleistuki: "not_relevant",
    });
  });

  expect(posted).toEqual([]);
});
