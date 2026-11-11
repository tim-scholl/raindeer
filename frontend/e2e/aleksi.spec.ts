import { readFile } from "node:fs/promises";

import { expect, test, type Page } from "@playwright/test";

import {
  api,
  expectNoSeriousViolations,
  password,
  signIn,
  signInTo,
} from "./support";

// A golden Kela decision: the demo worker (`just demo-up`) replays its intake from the cassettes,
// and its review gives the decision, its deadline and their findings.
const DECISION =
  "../evals/fixtures/documents/aleksi-housing-allowance-revised.pdf";

// An agent's answer: replayed on `just demo-up` it comes in seconds; recorded on
// `just demo-record` the models are live (evals/fixtures/llm/demo/README.md).
const AGENT_TIMEOUT = 180_000;

/** No element extends past a 360 px viewport; a failure names the elements. */
async function expectNoOverflow(page: Page) {
  const overflowing = await page.evaluate(() =>
    [...document.querySelectorAll("body *")]
      .filter((e) => e.getBoundingClientRect().right > innerWidth)
      .map((e) => `${e.tagName.toLowerCase()}.${e.getAttribute("class")}`),
  );
  expect(overflowing).toEqual([]);
}

/** axe at desktop and phone width, and no horizontal scrolling at 360 px. */
async function check(page: Page) {
  await expectNoSeriousViolations(page);
  await page.setViewportSize({ width: 360, height: 780 });
  await expectNoSeriousViolations(page);
  await expectNoOverflow(page);
  await page.setViewportSize({ width: 1280, height: 720 });
}

/**
 * Answers the questions with the first choice, a municipality or a small number, skipping what
 * may be skipped; each input kind is checked the first time it shows. A required date question
 * would stall here: the catalog's only one (`situation_since`) is optional.
 */
async function answerOnboarding(page: Page) {
  const done = page.getByRole("heading", { name: "Bring your documents" });
  const skip = page.getByRole("button", { name: "Skip", exact: true });
  const radio = page.getByRole("radio").first();
  const date = page.locator("main input[type=date]");
  const text = page.locator("main input[type=text]");
  const checked = new Set<string>();
  await expect(page.getByText(/^Question 1 of/)).toBeVisible();
  while (!(await done.isVisible())) {
    const progress = await page.getByText(/^Question \d+ of/).textContent();
    const kind = (await radio.isVisible())
      ? "choice"
      : (await date.isVisible())
        ? "date"
        : (await text.getAttribute("list"))
          ? "municipality"
          : "number";
    if (!checked.has(kind)) {
      checked.add(kind);
      await check(page);
    }
    if (await skip.isVisible()) await skip.click();
    else {
      if (kind === "choice") await radio.check();
      else await text.fill(kind === "municipality" ? "Tampere" : "1");
      await page.getByRole("button", { name: "Next", exact: true }).click();
    }
    // The next question, or the checklist after the last.
    await expect(done.or(page.getByText(/^Question \d+ of/))).not.toHaveText(
      progress!,
    );
  }
}

test("Aleksi's story: from sign-in to a deleted account", async ({
  page,
  context,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");
  test.setTimeout(600_000);

  // An empty case file: delete what an earlier run left, then sign in again as a new user.
  await signInTo(page, "/now");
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

  // Sign in, the deal, onboarding.
  await page.goto("/now");
  await signIn(page);
  await page.waitForURL(/\/welcome$/);
  await check(page);
  await page.getByRole("button", { name: "Continue" }).click();
  await page.waitForURL(/\/onboarding$/);
  await answerOnboarding(page);
  await check(page);

  // Upload the decision and review it.
  await page.getByRole("link", { name: "Upload documents" }).click();
  await page.waitForURL(/\/documents$/);
  await check(page);
  await page.getByLabel("Choose a file").setInputFiles(DECISION);
  await expect(page.getByText(/Waiting to be read|Being read/)).toBeVisible();
  await page.getByRole("link", { name: /New document|decision/i }).click();
  await expect(page.getByRole("heading", { name: "Your review" })).toBeVisible({
    timeout: 45_000,
  });
  await check(page);
  await page.getByRole("button", { name: "Send the review" }).click();
  await expect(page.getByText("Reviewed", { exact: true })).toBeVisible();

  // Now: the decision's deadline, as a finding. (`new_decision` comes only with a letter that
  // revises an earlier one in the file; Aleksi's is the first.)
  await page.getByRole("link", { name: "Now" }).click();
  await expect(
    page.getByRole("heading", { level: 3, name: /^Deadline found: / }),
  ).toBeVisible();
  await check(page);

  // The decision.
  await page.getByRole("link", { name: "Open the decision" }).first().click();
  await page.waitForURL(/\/decisions\/[^/]+$/);
  const decisionUrl = page.url();
  await expect(
    page.getByRole("heading", { name: "If you disagree" }),
  ).toBeVisible();
  await check(page);

  // Its explanation, in the UI's language (ADR-0024): each mode, then a law section it cites.
  const explanation = page.getByRole("region", { name: "What this means" });
  await explanation
    .getByRole("button", { name: "Explain this decision" })
    .click();
  const modes = explanation.getByRole("group", { name: "Explanation style" });
  await expect(modes).toBeVisible({ timeout: AGENT_TIMEOUT });
  await check(page);
  for (const mode of ["Easy language", "Legal detail"]) {
    await modes.getByRole("button", { name: mode }).click();
    await expect(modes.getByRole("button", { name: mode })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await check(page);
  }
  // A section citation's button reads "<statute> <section> §".
  await explanation.getByRole("button", { name: /§/ }).first().click();
  // Loaded: the sheet's title is the section's ("34 §, …"), not its loading title.
  await expect(
    page.getByRole("dialog").getByRole("heading", { name: /§/ }),
  ).toBeVisible();
  await check(page);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();

  // The chat beside the decision (1280 px): a question, answered with the agent's proposal.
  const chat = page.getByRole("complementary", {
    name: "Ask about this decision",
  });
  await chat
    .getByRole("textbox", { name: "Your question" })
    .fill("Can you track the appeal deadline of this decision for me?");
  await chat.getByRole("button", { name: "Ask", exact: true }).click();
  const accept = chat.getByRole("button", { name: "Accept" });
  await expect(accept).toBeVisible({ timeout: AGENT_TIMEOUT });
  await expect(chat.getByText("Mentioned in this answer")).toBeVisible();
  await expectNoSeriousViolations(page);
  // The same thread in the phone's sheet.
  await page.setViewportSize({ width: 360, height: 780 });
  await page.getByRole("button", { name: "Ask about this decision" }).click();
  await expect(
    page.getByRole("dialog").getByRole("button", { name: "Accept" }),
  ).toBeVisible();
  await expectNoSeriousViolations(page);
  await expectNoOverflow(page);
  await page.keyboard.press("Escape");
  await page.setViewportSize({ width: 1280, height: 720 });

  // Accepted from the chat (instead of the page's "Track deadline"): tracked without a reload.
  await accept.click();
  await expect(
    chat.getByText("Accepted: the deadline is now tracked."),
  ).toBeFocused();
  await expect(
    page.getByRole("button", { name: "Mark done" }).first(),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Track deadline" }),
  ).toHaveCount(0);
  await check(page);

  // The appeal the decision's instructions give: a field filled, ready, then submitted by the
  // user. The server picks the type from the appeal route and the letter language (ADR-0025).
  await page.getByRole("button", { name: "Draft request" }).click();
  await page.waitForURL(/\/drafts\/[^/]+$/);
  await expect(
    page.getByRole("heading", { level: 1, name: "Appeal" }),
  ).toBeVisible();
  await expect(page.getByText("Letter in Finnish")).toBeVisible();
  await check(page);
  await page
    .getByRole("textbox", { name: "In your own words" })
    .fill("TEST Tulot on arvioitu liian suuriksi.");
  // Saved before the next step: an edit landing after "ready" would return it to drafting.
  const saved = page.waitForResponse(
    (response) =>
      response.url().endsWith("/commands/update_draft_fields") && response.ok(),
  );
  await page.getByRole("button", { name: "Save" }).click();
  await saved;

  // The drafter writes the letter's text in Finnish, the letter's language.
  const letter = page.getByRole("region", { name: "Letter" });
  await letter.getByRole("button", { name: "Write the text" }).click();
  // The button stays (disabled) until the refetch shows the text preparing or, replayed, already
  // written; it comes back only if writing failed. Preparing lasts until the worker's job
  // records the text (the page polls every 5 s).
  await expect(
    letter.getByRole("button", { name: "Write the text" }),
  ).toBeHidden();
  await expect(letter.getByText("Writing the text…")).toBeHidden({
    timeout: AGENT_TIMEOUT,
  });
  await expect(letter.getByText("The text couldn't be written.")).toBeHidden();
  await check(page);

  // Downloaded as the API names them, dated on the demo instant.
  for (const [format, name, magic] of [
    ["Word (DOCX)", "appeal-2026-10-05.docx", "PK"],
    ["PDF", "appeal-2026-10-05.pdf", "%PDF"],
  ]) {
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: format, exact: true }).click();
    expect((await download).suggestedFilename()).toBe(name);
    const head = await readFile(await (await download).path());
    expect(head.subarray(0, magic.length).toString("latin1")).toBe(magic);
  }

  await page.getByRole("button", { name: "Mark as ready" }).click();
  await page.getByRole("button", { name: "I've submitted it" }).click();
  await expect(
    page.getByRole("button", { name: "Yes, I sent it myself" }),
  ).toBeFocused();
  await check(page);
  await page.getByRole("button", { name: "Yes, I sent it myself" }).click();
  await expect(page.getByText(/^You marked it submitted on /)).toBeVisible();
  // The field as saved (the letter's preview has it too).
  await expect(
    page
      .getByRole("region", { name: /^Details/ })
      .getByText("TEST Tulot on arvioitu liian suuriksi."),
  ).toBeVisible();

  // Benefits and What if: their views as far as data exists without the rules engine.
  await page.getByRole("link", { name: "Benefits" }).click();
  await expect(
    page.getByRole("heading", { level: 1, name: "Your benefits" }),
  ).toBeVisible();
  await check(page);
  await page.getByRole("link", { name: "What if" }).click();
  await expect(
    page.getByRole("heading", { level: 1, name: "What if" }),
  ).toBeVisible();
  await check(page);

  // Timeline leads back to the decision.
  await page.getByRole("link", { name: "Timeline" }).click();
  await page.waitForURL(/\/timeline$/);
  await expect(
    page.getByRole("link", { name: "Open the decision" }).first(),
  ).toHaveAttribute("href", new URL(decisionUrl).pathname);
  await check(page);

  // The appeal among the drafts, submitted.
  await page.getByRole("link", { name: "Drafts" }).click();
  await page.waitForURL(/\/drafts$/);
  await expect(
    page
      .getByRole("region", { name: "Submitted" })
      .getByRole("link", { name: "Appeal" }),
  ).toBeVisible();
  await check(page);

  // Your file, and where a value comes from; it and Settings are in the user menu.
  await page.getByRole("button", { name: "Account" }).click();
  await page.getByRole("link", { name: "Your file" }).click();
  await page.waitForURL(/\/your-file$/);
  await check(page);
  await page
    .getByRole("button", { name: /Show where this comes from$/ })
    .first()
    .click();
  await expect(
    page.getByRole("dialog", { name: "Where this comes from" }),
  ).toBeVisible();
  await check(page);
  await page.keyboard.press("Escape");

  // Switch to Finnish; the rest of the story is in Finnish.
  await page.getByRole("button", { name: "Account" }).click();
  await page.getByRole("link", { name: "Settings" }).click();
  await page.waitForURL(/\/settings$/);
  await page.getByRole("radio", { name: "Suomi" }).check();
  await page.getByRole("button", { name: "Save" }).click();
  await expect(
    page.getByRole("heading", { level: 1, name: "Asetukset" }),
  ).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("lang", "fi");
  await check(page);

  // Export, then delete the account, which signs out.
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Lataa tietosi" }).click();
  const bundle = JSON.parse(
    await readFile(await (await download).path(), "utf8"),
  );
  expect(JSON.stringify(bundle)).toContain("housing_allowance");

  await page.getByLabel("Vahvista kirjoittamalla POISTA").fill("POISTA");
  await page.getByRole("button", { name: "Poista tietoni" }).click();
  // Without the ID token, Keycloak asks to confirm (as in sign-in.spec.ts).
  // Keycloak's own page, in English (the app's "Kirjaudu ulos" is in the closed user menu).
  await page.getByRole("button", { name: "Logout", exact: true }).click();
  await expect(page.getByLabel(/username/i)).toBeVisible();
});
