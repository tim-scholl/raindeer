import { readFile } from "node:fs/promises";

import { expect, test, type Page } from "@playwright/test";

import {
  answerOnboarding,
  api,
  check,
  confirmSignOut,
  expectNoOverflow,
  expectNoSeriousViolations,
  password,
  signInFromLanding,
  signInTo,
} from "./support";

// A golden Kela decision: the demo worker (`just demo-up`) replays its intake from the cassettes,
// and its review gives the decision, its deadline and their findings.
const DECISION =
  "../evals/fixtures/documents/aleksi-housing-allowance-revised.pdf";

// An agent's answer: replayed on `just demo-up` it comes in seconds; recorded on
// `just demo-record` the models are live (evals/fixtures/llm/demo/README.md).
const AGENT_TIMEOUT = 180_000;

// `RAINDEER_SCREENSHOTS=1 just e2e aleksi` also saves the decision's screenshots (task 10.5), the
// draft's with its letter (task 10.11b), the chat's and the sheets' (10.12b), and the document's
// with its original (10.16).
const SCREENSHOTS = process.env.RAINDEER_SCREENSHOTS === "1";

// The full Chromium: Playwright's headless shell has no PDF viewer (`navigator.pdfViewerEnabled`
// false), so the document's page would offer a link instead of showing the original (task 10.16).
// Its window as tall as the tallest screenshot: beyond the window it repeats the page's top.
test.use({
  channel: "chromium",
  launchOptions: { args: ["--window-size=1280,8000"] },
});

const sizes = [
  { device: "desktop", width: 1280, height: 900 },
  { device: "mobile", width: 360, height: 780 },
] as const;

/**
 * A screen at 1280 and 360 px in both themes with reduced motion; the screenshots if asked, as
 * `<shot>-<device>-<scheme>.png`. `fullPage`: the desktop shot at its viewport, for a page sized
 * to it (the original's frame, 10.16), which a stretched viewport would grow.
 */
async function checkScreen(
  page: Page,
  step: string,
  shot: string,
  { fullPage = false } = {},
) {
  for (const colorScheme of ["light", "dark"] as const)
    for (const { device, width, height } of sizes)
      await test.step(`${step}, ${colorScheme}, ${width} px`, async () => {
        await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
        await page.setViewportSize({ width, height });
        await expectNoSeriousViolations(page);
        if (device === "mobile") await expectNoOverflow(page);
        if (SCREENSHOTS) {
          const desktopPage = fullPage && device === "desktop";
          if (!desktopPage) {
            // The whole page in one viewport, so the fixed side bar and mobile bar sit where they do.
            const full = await page.evaluate(
              () => document.documentElement.scrollHeight,
            );
            await page.setViewportSize({
              width,
              height: Math.max(height, full),
            });
          }
          // A page that got shorter (a review sent at its end) keeps its scroll.
          await page.evaluate(() => window.scrollTo(0, 0));
          await page.screenshot({
            path: `../docs/tasks/screenshots/${shot}-${device}-${colorScheme}.png`,
            animations: "disabled",
            fullPage: desktopPage,
          });
        }
      });
  await page.emulateMedia({ colorScheme: "light", reducedMotion: null });
  await page.setViewportSize({ width: 1280, height: 720 });
}

/** The decision in one explanation mode (task 10.5). */
const checkDecision = (page: Page, mode: string) =>
  checkScreen(page, `decision, ${mode}`, `10.5-decision-${mode}`);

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

  // From the landing page: sign in, the deal, onboarding.
  await signInFromLanding(page);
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
  // At 1280 px the document's page shows the PDF in the browser's viewer, from the inline file.
  const original = page.waitForResponse(
    (response) =>
      response.url().includes("/file?disposition=inline") &&
      response.request().frame() !== page.mainFrame(),
    { timeout: 45_000 },
  );
  await page.getByRole("link", { name: /New document|decision/i }).click();
  await expect(page.getByRole("heading", { name: "Your review" })).toBeVisible({
    timeout: 45_000,
  });
  const file = await original;
  expect(file.status()).toBe(200);
  expect(file.headers()["content-type"]).toBe("application/pdf");
  expect(file.headers()["content-disposition"]).toMatch(/^inline; /);
  await expect(
    page
      .getByRole("region", { name: "The original" })
      .locator('iframe[title="The original"]'),
  ).toBeVisible();
  await checkScreen(page, "document's review", "10.16-document-review", {
    fullPage: true,
  });
  // The original stays whole in view while the review scrolls.
  await page
    .getByRole("button", { name: "Send the review" })
    .scrollIntoViewIfNeeded();
  expect(await page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
  const box = await page
    .getByRole("region", { name: "The original" })
    .boundingBox();
  expect(box!.y).toBeGreaterThanOrEqual(0);
  expect(box!.y + box!.height).toBeLessThanOrEqual(page.viewportSize()!.height);
  await page.getByRole("button", { name: "Send the review" }).click();
  await expect(page.getByText("Reviewed", { exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "Decisions" })).toBeVisible();
  await checkScreen(page, "document reviewed", "10.16-document-reviewed", {
    fullPage: true,
  });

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
  const modes = explanation.getByRole("radiogroup", {
    name: "Explanation style",
  });
  await expect(modes).toBeVisible({ timeout: AGENT_TIMEOUT });
  // The headline once: the replayed plain language opens with the same sentence (task 10.5).
  await expect(explanation.getByText(/^Kela decided to grant/)).toHaveCount(1);
  await checkDecision(page, "plain");
  for (const [mode, name] of [
    ["easy", "Easy language"],
    ["legal", "Legal detail"],
  ] as const) {
    await modes.getByRole("radio", { name }).click();
    await expect(modes.getByRole("radio", { name })).toBeChecked();
    await checkDecision(page, mode);
  }
  // A section citation's mark and its source at the foot read "<statute> <section> §".
  await explanation.getByRole("button", { name: /§/ }).first().click();
  // Loaded: the sheet's title is the section's ("34 §, …"), not its loading title.
  await expect(
    page.getByRole("dialog").getByRole("heading", { name: /§/ }),
  ).toBeVisible();
  await checkScreen(page, "section sheet", "10.12b-section");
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
  // At 360 px the panel is a button at the foot of the page.
  await checkScreen(page, "chat", "10.12b-chat");
  // The same thread in the phone's sheet, a phone's only.
  for (const colorScheme of ["light", "dark"] as const)
    await test.step(`chat sheet, ${colorScheme}, 360 px`, async () => {
      await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
      await page.setViewportSize({ width: 360, height: 780 });
      await page
        .getByRole("button", { name: "Ask about this decision" })
        .click();
      await expect(
        page.getByRole("dialog").getByRole("button", { name: "Accept" }),
      ).toBeVisible();
      await expectNoSeriousViolations(page);
      await expectNoOverflow(page);
      if (SCREENSHOTS)
        await page.screenshot({
          path: `../docs/tasks/screenshots/10.12b-chat-sheet-mobile-${colorScheme}.png`,
          animations: "disabled",
        });
      await page.keyboard.press("Escape");
      await expect(page.getByRole("dialog")).toBeHidden();
    });
  await page.emulateMedia({ colorScheme: "light", reducedMotion: null });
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
  await checkScreen(page, "draft with its letter", "10.11b-draft-letter");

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

  // Timeline leads back to the decision from its appeal deadline. (The letter has two rows, so two
  // decision events, each with its own link, stand above it; task 10.8.)
  await page.getByRole("link", { name: "Timeline" }).click();
  await page.waitForURL(/\/timeline$/);
  await expect(
    page
      .getByRole("list", { name: "Your timeline" })
      .getByRole("article")
      .filter({ has: page.getByRole("heading", { name: "Appeal" }) })
      .getByRole("link", { name: "Open the decision" }),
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
  await expect(
    page.getByRole("dialog").getByRole("list").first(),
  ).toBeVisible();
  await checkScreen(page, "provenance drawer", "10.12b-provenance");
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
  await confirmSignOut(page);
  // The deletion ends on the landing page (ADR-0030), in his language.
  await expect(page).toHaveURL("http://localhost:3100/");
  await expect(
    page.getByRole("heading", {
      level: 1,
      name: "Tiedä, mihin sinulla on oikeus.",
    }),
  ).toBeVisible();
});
