import { expect, test, type Page } from "@playwright/test";

import { api, checkScreen, password, signIn } from "./support";

/**
 * The student pack on the demo's fifth account (phase 12, task 12.5): `iida.testi` with Iida's
 * file and her months of study grant, as `just demo` and `just demo-reset` seed it
 * (`evals/personas/iida.yaml`, `evals/personas/study_aid/iida.yaml`), on the demo clock 5 October
 * 2026. Run against the demo: `RAINDEER_E2E_REUSE_SERVER=1 just e2e student --project=default`.
 *
 * The figures are task 12.1's `iida` case: counted so far 18,400.00, October to December
 * estimated at 3,000.00, the limit 22,364 for eight months of aid, 5,036.00 over it, three months
 * recovered for 1,855.60, and a pay of 1,500.00 a month recovering one month for 618.53.
 *
 * The checks only read: the previews are reads with a body, and no command and no agent request
 * reaches the API, so the file stays as seeded and nothing is sent to a model.
 */

/** Previews ask a question and write nothing (`POST /v1/study-aid/preview`, the What if's own). */
const READS = new Set([
  "/api/v1/study-aid/preview",
  "/api/v1/scenarios/preview",
]);

/** Every request to the API that is neither a GET nor a preview, recorded from here on. */
function writesTo(page: Page): string[] {
  const writes: string[] = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (
      request.method() !== "GET" &&
      path.startsWith("/api/") &&
      !READS.has(path)
    )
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

test("Iida's study grant: the Now card, the Benefits card and its preview", async ({
  page,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");
  test.setTimeout(180_000);
  const posted = writesTo(page);
  await signInAs(page, "iida.testi@example.com");

  await test.step("Now: the income limit finding", async () => {
    const card = page.getByRole("article", {
      name: "Your earnings may pass the study grant limit for 2026",
    });
    await expect(card).toBeVisible();
    // The engine's figures, in the card's sentence and under it.
    await expect(card).toContainText("€27,400.00");
    await expect(card).toContainText("€5,036.00 over the limit of €22,364.00");
    await expect(card).toContainText(
      "Kela would recover €1,855.60 for 3 months of grant.",
    );
    await expect(card).toContainText("This is an estimate.");
    await expect(card).toContainText(
      "Give up 3 months to stay within the limit: December 2026 (cancel), November 2026 (cancel), and October 2026 (return).",
    );
    await expect(card).toContainText("Return date: April 30, 2027");
    // Track and Dismiss act on the proposed deadline; they are only looked at here.
    await expect(
      card.getByRole("button", { name: "Track deadline" }),
    ).toBeVisible();
    await expect(card.getByRole("button", { name: "Dismiss" })).toBeVisible();
    await expect(
      card.getByRole("link", { name: "See the study grant on Benefits" }),
    ).toHaveAttribute("href", "/benefits?year=2026#study-aid");
    await checkScreen(page, "Now with the income limit finding");
  });

  await test.step("Now: the room left and the job searches", async () => {
    const room = page.getByRole("region", {
      name: "Room left for your study grant in 2026",
    });
    await expect(room).toBeVisible();
    // The engine's headroom leads, the engine's excess is the projection beneath it.
    await expect(room).toContainText("€4,338.00");
    await expect(room).toContainText(
      "On your expected income you would end 2026 €5,036.00 over the limit.",
    );
    await expect(
      room.getByRole("link", { name: "See the calculation on Benefits" }),
    ).toHaveAttribute("href", "/benefits#study-aid");
    // Iida lives in Helsinki (091) and reads English; the links open the sites' own searches.
    await expect(
      room.getByRole("heading", { name: "Jobs near you" }),
    ).toBeVisible();
    await expect(room).toContainText("rAIndeer only opens the search");
    const tyomarkkinatori = room.getByRole("link", {
      name: /^Työmarkkinatori: part-time jobs in Helsinki/,
    });
    await expect(tyomarkkinatori).toHaveAttribute(
      "href",
      "https://tyomarkkinatori.fi/en/personal-customers/vacancies?m=091&wt=02",
    );
    const linkedin = room.getByRole("link", {
      name: /^LinkedIn: jobs in Helsinki/,
    });
    await expect(linkedin).toHaveAttribute(
      "href",
      "https://www.linkedin.com/jobs/search/?location=Helsinki%2C%20Finland",
    );
    for (const link of [tyomarkkinatori, linkedin]) {
      await expect(link).toHaveAttribute("target", "_blank");
      await expect(link).toHaveAttribute("rel", "noopener noreferrer");
    }
    await checkScreen(page, "Now with the room left and the job searches");
  });

  await test.step("Benefits: the study grant card", async () => {
    await open(page, "/benefits", "Your benefits");
    const card = page.locator("#study-aid");
    await expect(
      card.getByRole("heading", { name: "Study grant income limit" }),
    ).toBeVisible();
    await expect(card.getByText("May pass the limit")).toBeVisible();
    // The tiles: income so far, the limit for eight months of aid, the room left, the projection.
    for (const [label, amount] of [
      ["Income counted so far", "€18,400.00"],
      ["Limit for 8 months of aid", "€22,364.00"],
      ["Room left to earn, tolerance included", "€4,338.00"],
      ["Income counted for 2026, projected", "€27,400.00"],
    ])
      await expect(
        card.locator('[data-slot="stat-tile"]').filter({ hasText: label }),
      ).toContainText(amount);
    await expect(card).toContainText(
      "Months that aren't recorded yet are counted at €3,000.00 a month",
    );
    await expect(card).toContainText(
      "Kela would recover €1,855.60 for 3 months of grant.",
    );
    await expect(card).toContainText(
      "Cancel December 2026 and November 2026, which aren't paid yet.",
    );
    await expect(card).toContainText(
      "Return October 2026, already paid, by April 30, 2027.",
    );
    // The year month by month: twelve rows, the eight months of aid among them.
    const table = card.getByRole("table", {
      name: "Study grant and income by month, 2026",
    });
    await expect(table.getByRole("row")).toHaveCount(13);
    await expect(table.getByText("Planned")).toHaveCount(2);
    // The page's figures are the API's.
    const view = await api(page, "/v1/study-aid");
    expect(view.status).toBe(200);
    expect(view.body.return_by).toBe("2027-04-30");
    const result = view.body.result;
    expect(
      [
        result.counted_so_far,
        result.limit,
        result.excess,
        result.recovery.total,
      ].map((m: { value: { cents: number } }) => m.value.cents),
    ).toEqual([1_840_000, 2_236_400, 503_600, 185_560]);
    await checkScreen(page, "Benefits with the study grant card");
  });

  await test.step("Benefits: the preview with a lower pay", async () => {
    const preview = page
      .locator("#study-aid")
      .getByRole("region", { name: "What if" });
    // The slider's own keys: 30 steps of 50 euros from the estimate's 3,000 to 1,500.
    const slider = preview.getByRole("slider", {
      name: "Expected monthly pay for the months not yet recorded",
    });
    await slider.focus();
    for (let i = 0; i < 30; i++) await slider.press("ArrowLeft");
    await expect(preview).toContainText(/Pay tried: .*1,500\.00/);
    await expect(preview).toContainText(
      "Kela would recover €618.53 for one month of grant.",
    );
    await expect(preview).toContainText("Cancel December 2026");
    await checkScreen(page, "Benefits with the preview");

    // Start over, then the suggested months: giving up three months leaves nothing to recover.
    await preview.getByRole("button", { name: "Start over" }).click();
    await preview
      .getByRole("button", { name: "Try the suggested months" })
      .click();
    await expect(preview).toContainText("Nothing would be recovered");
    await expect(preview.getByRole("checkbox", { checked: true })).toHaveCount(
      3,
    );
  });

  expect(posted).toEqual([]);
});

test("Iida's What if: a job with a lower pay shows its effect on the study grant limit", async ({
  page,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");
  test.setTimeout(180_000);
  const posted = writesTo(page);
  await signInAs(page, "iida.testi@example.com");
  await open(page, "/what-if", "What if");

  // A job at 1,500.00 a month for October to December, replacing her current job: the same pay
  // in every month the study grant card estimates.
  await page.getByRole("button", { name: /^I take a job/ }).click();
  const form = page.getByRole("form", { name: "I take a job" });
  await expect(form).toBeVisible();
  await form.getByRole("textbox", { name: "Gross pay per month" }).fill("1500");
  await form
    .getByRole("group", { name: "Working time" })
    .getByRole("radio", { name: "Full time" })
    .check();
  await form
    .getByRole("combobox", { name: "Start month" })
    .selectOption("2026-10-01");
  await form
    .getByRole("group", { name: "How long" })
    .getByRole("radio", { name: "Three months" })
    .check();
  await form
    .getByRole("group", { name: "Does this job replace your current job?" })
    .getByRole("radio", { name: "Yes" })
    .check();

  const result = page.getByRole("region", { name: "Result" });
  await expect(result).toBeVisible({ timeout: 15_000 });
  const block = result.getByRole("region", {
    name: "Study grant income limit",
  });
  await expect(block).toBeVisible({ timeout: 15_000 });
  await expect(block).toContainText(/1,500\.00/);
  await expect(block).toContainText(
    "Kela would recover €618.53 for one month of grant.",
  );
  await expect(block).toContainText("December 2026 (cancel)");
  await expect(
    block.getByRole("link", { name: "Open the study grant on Benefits" }),
  ).toHaveAttribute("href", "/benefits#study-aid");
  await checkScreen(page, "What if with the study grant block");

  expect(posted).toEqual([]);
});
