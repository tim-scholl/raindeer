import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { expect, test, type Page } from "@playwright/test";

import {
  api,
  expectNoMotionOnRefetch,
  expectNoSeriousViolations,
  password,
  resetMedia,
  signInTo,
} from "./support";

/**
 * No element extends past a 360 px viewport, as `support.ts` checks, except inside a box that
 * scrolls sideways: the result's month tables do, in their own focusable box (tables are exempt
 * from reflow, WCAG 1.4.10), as what-if.spec.ts counts them.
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

/** The screen at 1280 and 360 px in both themes with reduced motion (the screen rule). */
async function checkScreen(page: Page, step: string) {
  await expectNoMotionOnRefetch(page);
  for (const colorScheme of ["light", "dark"] as const)
    for (const [width, height] of [
      [1280, 900],
      [360, 780],
    ])
      await test.step(`${step}, ${colorScheme}, ${width} px`, async () => {
        await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
        await page.setViewportSize({ width, height });
        await expectNoSeriousViolations(page);
        if (width === 360) await expectNoOverflow(page);
      });
  await resetMedia(page);
}

// The What if assistant (task 11.7, ADR-0033) in the browser, with the chat route answered from
// the recorded streams of task 11.3 (docs/api/examples/what-if-*.sse): the model is not called
// (D13), the rest is the running stack: the catalog, the case file, the preview and save_scenario.
// Run it with `just demo-up` and `just e2e what-if-assistant`.

// Relative to frontend/, where the run starts (as support.ts reads ../infra).
const EXAMPLES = join(process.cwd(), "../docs/api/examples");
const stream = (name: string) => readFileSync(join(EXAMPLES, name), "utf8");

// The demo instant (`just demo-up`, ADR-0027), also the browser's clock: the form offers months
// from the browser's today, the API reckons them from its own.
const DEMO_NOW = new Date("2026-10-05T09:00:00+03:00");

/** Answers `POST /api/v1/chat` with the recorded streams in turn; every other route is the API's. */
async function answerFromExamples(page: Page, streams: string[]) {
  const asked: unknown[] = [];
  await page.route("**/api/v1/chat", async (route) => {
    const request = route.request();
    if (request.method() !== "POST") return route.continue();
    asked.push(request.postDataJSON());
    await route.fulfill({
      status: 200,
      headers: {
        "content-type": "text/event-stream",
        "x-vercel-ai-ui-message-stream": "v1",
      },
      body: streams[Math.min(asked.length, streams.length) - 1],
    });
  });
  return asked;
}

test("What if assistant: a simulation and its form, then the AI estimates", async ({
  page,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");
  test.setTimeout(180_000);

  // Aleksi's case file, as the demo's steps seed it: the form's preview needs a baseline.
  execFileSync("just", ["seed", "aleksi", "--user", "aino.testi"], {
    cwd: "..",
    stdio: "pipe",
  });
  const asked = await answerFromExamples(page, [
    stream("what-if-simulation.sse"),
    stream("what-if-estimate.sse"),
  ]);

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
  await page.evaluate(() => {
    document.cookie = "raindeer_locale=en; path=/; samesite=lax";
  });
  await page.reload();
  await expect(
    page.getByRole("heading", { level: 1, name: "What if" }),
  ).toBeVisible();

  // The panel beside the page (1280 px): its title, and the empty state as the first line.
  const panel = page.getByRole("complementary", { name: "Ask what if" });
  await expect(panel).toBeVisible();
  await expect(
    panel.getByText(/^Describe a change in your own words/),
  ).toBeVisible();
  await checkScreen(page, "empty panel");

  // A described change of a catalog type, answered with the engine's simulation.
  await panel
    .getByRole("textbox", { name: "Your question" })
    .fill(
      "If I got a full-time job at 1,600 euros a month from November for three months?",
    );
  await panel.getByRole("button", { name: "Ask", exact: true }).click();
  const simulation = panel.getByRole("group", { name: "I take a job" });
  await expect(simulation).toBeVisible();
  expect(asked[0]).toMatchObject({ agent: "what_if", locale: "en" });
  expect(asked[0]).not.toHaveProperty("context");
  await expect(
    panel.getByText(
      "One statement was left out because its source couldn't be checked.",
    ),
  ).toBeVisible();
  await simulation
    .getByRole("button", { name: "Show the calculation" })
    .click();
  const trace = simulation
    .getByRole("button", { name: "How this was calculated with the change" })
    .first();
  await trace.click();
  await expect(trace).toHaveAttribute("aria-expanded", "true");
  await expect(
    simulation.getByRole("list", { name: "Calculation steps" }).first(),
  ).toBeVisible();
  await checkScreen(page, "simulation");

  // "Open in the form": the form of the type with the inputs of the question, marked as such.
  await simulation.getByRole("button", { name: "Open in the form" }).click();
  const form = page.getByRole("form", { name: "I take a job" });
  await expect(form).toBeVisible();
  // The form took the focus, as the page's other views do when they replace one.
  await expect(
    page.getByRole("heading", { level: 2, name: "I take a job" }),
  ).toBeFocused();
  await expect(
    page
      .getByRole("note")
      .filter({ hasText: "These answers come from your question" }),
  ).toBeVisible();
  await expect(
    form.getByRole("textbox", { name: "Gross pay per month" }),
  ).toHaveValue("1600");
  await expect(
    form
      .getByRole("group", { name: "Working time" })
      .getByRole("radio", { name: "Full time" }),
  ).toBeChecked();
  await expect(form.getByRole("combobox", { name: "Start month" })).toHaveValue(
    "2026-11-01",
  );
  await expect(
    form
      .getByRole("group", { name: "How long" })
      .getByRole("radio", { name: "Three months" }),
  ).toBeChecked();
  await expect(form.getByText("Taken from your question.")).toHaveCount(5);
  await checkScreen(page, "prefilled form");

  // Saving is the form's own, through save_scenario.
  const save = form.getByRole("button", { name: "Save this scenario" });
  await expect(save).toBeEnabled({ timeout: 15_000 });
  await save.click();
  await expect(
    page.getByText(
      "Saved. You can come back to it from the list on this page.",
    ),
  ).toBeVisible();
  await page.getByRole("button", { name: "Back to What if" }).click();

  // A combined change and AI estimates: free-form, so no form and no saving.
  await panel
    .getByRole("textbox", { name: "Your question" })
    .fill(
      "What if the job starts in December and I move to Helsinki in January?",
    );
  await panel.getByRole("button", { name: "Ask", exact: true }).click();
  const free = panel.getByRole("group", {
    name: "Your changes, month by month",
  });
  await expect(free).toBeVisible();
  await expect(
    free.getByRole("button", { name: "Open in the form" }),
  ).toHaveCount(0);
  await expect(
    free.getByText(
      "This calculation can't be saved. It stays in this conversation.",
    ),
  ).toBeVisible();

  const estimates = panel.getByRole("group", { name: /^(Kuinka|Ero)/ });
  await expect(estimates).toHaveCount(3);
  const rent = estimates.first();
  await expect(rent.getByText("AI estimate", { exact: true })).toBeVisible();
  await rent
    .getByRole("button", { name: "Show the working and sources" })
    .click();
  await expect(
    rent.getByText("rise: new rent − current rent = €170.00 a month"),
  ).toBeVisible();
  // The notice: AI output, an estimate, not legal advice; once for the answer.
  const notice = panel.getByRole("note");
  await expect(notice).toHaveCount(1);
  await expect(notice).toContainText("not legal advice");

  // An input read from the case file opens its origin chain.
  await rent.getByRole("button", { name: "From your file: Fact" }).click();
  await expect(
    page.getByRole("dialog", { name: "Where this comes from" }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();
  await checkScreen(page, "estimates");

  // At 360 px the conversation is a sheet behind a button, estimates included.
  await page.setViewportSize({ width: 360, height: 780 });
  await page.getByRole("button", { name: "Ask what if" }).click();
  const sheet = page.getByRole("dialog", { name: "Ask what if" });
  await expect(
    sheet.getByText("AI estimate", { exact: true }).first(),
  ).toBeVisible();
  await expectNoSeriousViolations(page);

  // The narrow path: a calculation opened in the sheet, then the form, which the sheet gives way to.
  const earlier = sheet.getByRole("group", { name: "I take a job" });
  await earlier.getByRole("button", { name: "Show the calculation" }).click();
  await expect(earlier.getByRole("group", { name: "Result" })).toBeVisible();
  await expectNoSeriousViolations(page);
  await earlier.getByRole("button", { name: "Open in the form" }).click();
  await expect(page.getByRole("dialog")).toBeHidden();
  await expect(
    page.getByRole("heading", { level: 2, name: "I take a job" }),
  ).toBeFocused();
});
