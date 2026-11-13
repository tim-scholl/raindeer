import { execFileSync } from "node:child_process";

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

// `RAINDEER_SCREENSHOTS=1 just e2e drafts` also saves the task's screenshots (task 10.11b).
const SCREENSHOTS = process.env.RAINDEER_SCREENSHOTS === "1";

const sizes = [
  { device: "desktop", width: 1280, height: 900 },
  { device: "mobile", width: 360, height: 780 },
] as const;

const command = (page: Page, name: string, body: unknown) =>
  api(page, `/v1/commands/${name}`, {
    method: "POST",
    headers: {
      "content-type": "application/json",
      "idempotency-key": crypto.randomUUID(),
    },
    body: JSON.stringify(body),
  });

/**
 * A screen at 1280 and 360 px in both themes with reduced motion (the screen rule): axe, no
 * overflow on a phone, and the screenshots if asked.
 */
async function checkScreen(
  page: Page,
  screen: "drafts" | "draft",
  title: string,
  variant: string,
) {
  for (const colorScheme of ["light", "dark"] as const)
    for (const { device, width, height } of sizes)
      await test.step(`${screen} ${variant}, ${colorScheme}, ${width} px`, async () => {
        await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
        await page.setViewportSize({ width, height });
        await expect(
          page.getByRole("heading", { level: 1, name: title }),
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
            path: `${screenshotDir}/10.11b-${screen}-${variant}-${device}-${colorScheme}.png`,
            animations: "disabled",
          });
        }
      });
  await page.emulateMedia({ colorScheme: "light", reducedMotion: null });
  await page.setViewportSize({ width: 1280, height: 720 });
}

/** The step `aria-current` marks, by its status's name. */
const currentStep = (page: Page) =>
  page
    .getByRole("list", { name: "Steps" })
    .locator('[aria-current="step"] [data-slot="step-label"]');

/** Starts a draft of `type` from the Drafts list's "Start a draft" card and waits for its page. */
async function startDraft(page: Page, type: string) {
  const start = page.getByRole("region", { name: "Start a draft" });
  await start.getByRole("combobox", { name: "Type" }).selectOption({
    label: type,
  });
  await start.getByRole("button", { name: "Start draft" }).click();
  await page.waitForURL(/\/drafts\/[^/]+$/);
  await expect(
    page.getByRole("heading", { level: 1, name: type }),
  ).toBeVisible();
}

test("Drafts with an empty file, and a new draft", async ({
  page,
  context,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");
  test.setTimeout(120_000);

  // An empty case file: delete what an earlier run left, then sign in again as a new user.
  await signInTo(page, "/drafts");
  const reset = await command(page, "delete_account", { confirm: true });
  expect(reset.status).toBe(200);
  await context.clearCookies();
  await page.goto("/drafts");
  await signIn(page);
  await page.waitForURL(/\/welcome$/);
  await acceptDeal(page, "/drafts");

  await expect(
    page.getByRole("heading", { level: 2, name: "No drafts yet" }),
  ).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Start a draft" }),
  ).toBeVisible();
  await checkScreen(page, "drafts", "Drafts and requests", "empty");

  // A type that starts from nothing: its page opens on the first step.
  await startDraft(page, "Data request");
  await expect(currentStep(page)).toHaveText("Draft");
  await expect(
    page.getByRole("region", { name: "Status" }).getByText("Current"),
  ).toBeVisible();
  for (const name of ["Details", "Letter", "Status", "Download"])
    await expect(page.getByRole("region", { name })).toBeVisible();
  await checkScreen(page, "draft", "Data request", "new");
});

test("Drafts with Aleksi's file: an appeal and a data request submitted", async ({
  page,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");
  test.setTimeout(180_000);

  // Aleksi's case file, as the demo's steps seed it (README, "Demo mode"), with no model call.
  execFileSync("just", ["seed", "aleksi", "--user", "aino.testi"], {
    cwd: "..",
    stdio: "pipe",
  });
  await signInTo(page, "/drafts");
  // The persona's file is in Finnish; the spec reads in English, as the others do.
  const english = await command(page, "update_preferences", { locale: "en" });
  expect(english.status).toBe(200);
  await page.evaluate(() => {
    document.cookie = "raindeer_locale=en; path=/; samesite=lax";
  });

  // An appeal of one of his decisions, as the decision's "Draft request" starts it: the server
  // takes the type from the appeal route. Through the API, so no explanation is asked for.
  const benefits = await api(page, "/v1/benefits");
  expect(benefits.status).toBe(200);
  const decisions: string[] = benefits.body.benefits.flatMap(
    (benefit: { latest_decision: { id: string } | null }) =>
      benefit.latest_decision ? [benefit.latest_decision.id] : [],
  );
  let appeal: string | undefined;
  for (const id of decisions) {
    const created = await command(page, "create_draft", {
      source_object: { type: "decision", id },
    });
    if (created.status !== 200) continue;
    appeal = created.body.objects.find(
      (o: { type: string }) => o.type === "draft",
    ).id;
    break;
  }
  expect(appeal).toBeTruthy();

  // Ready, then submitted by the user, who confirms they sent it themselves.
  await page.goto(`/drafts/${appeal}`);
  await expect(
    page.getByRole("heading", { level: 1, name: "Appeal" }),
  ).toBeVisible();
  await expect(currentStep(page)).toHaveText("Draft");
  await page.getByRole("button", { name: "Mark as ready" }).click();
  await expect(currentStep(page)).toHaveText("Ready to submit");
  await page.getByRole("button", { name: "I've submitted it" }).click();
  await expect(
    page.getByRole("button", { name: "Yes, I sent it myself" }),
  ).toBeFocused();
  await page.getByRole("button", { name: "Yes, I sent it myself" }).click();
  await expect(currentStep(page)).toHaveText("Submitted");
  await expect(page.getByText(/^You marked it submitted on /)).toBeVisible();
  // Focus on the next step's button, not lost with the confirmation.
  await expect(
    page.getByRole("button", { name: "Mark as awaiting reply" }),
  ).toBeFocused();
  const status = page.getByRole("region", { name: "Status" });
  await expect(status.getByText("Done")).toHaveCount(2);
  await checkScreen(page, "draft", "Appeal", "submitted");

  // A data request, the type the reply table gives a period, submitted the same way: its reply
  // is expected; and one more left at its first step.
  await page.getByRole("link", { name: "All drafts" }).click();
  await page.waitForURL(/\/drafts$/);
  await startDraft(page, "Data request");
  await page.getByRole("button", { name: "Mark as ready" }).click();
  await expect(currentStep(page)).toHaveText("Ready to submit");
  await page.getByRole("button", { name: "I've submitted it" }).click();
  await page.getByRole("button", { name: "Yes, I sent it myself" }).click();
  await expect(currentStep(page)).toHaveText("Submitted");
  await expect(status.getByText("Reply expected")).toBeVisible();
  await page.getByRole("link", { name: "All drafts" }).click();
  await page.waitForURL(/\/drafts$/);
  await startDraft(page, "Data request");
  await page.getByRole("link", { name: "All drafts" }).click();
  await page.waitForURL(/\/drafts$/);

  // The list by status: each draft a card that is one link, its status as a chip.
  const submitted = page.getByRole("region", { name: "Submitted" });
  await expect(submitted.getByRole("listitem")).toHaveCount(2);
  const card = submitted
    .getByRole("listitem")
    .filter({ has: page.getByRole("link", { name: "Appeal" }) });
  await expect(card.getByRole("link")).toHaveCount(1);
  await expect(
    page
      .getByRole("region", { name: "Draft", exact: true })
      .getByRole("link", { name: "Data request" }),
  ).toBeVisible();
  await checkScreen(page, "drafts", "Drafts and requests", "aleksi");

  // The reply's origin opens over the list, above the card's stretched link.
  const reply = submitted
    .getByRole("listitem")
    .filter({ has: page.getByRole("link", { name: "Data request" }) });
  await expect(reply.getByText("Reply expected")).toBeVisible();
  await reply
    .getByRole("button", { name: /Show where this comes from$/ })
    .click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(page).toHaveURL(/\/drafts$/);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();

  // The whole card opens the draft, not only its title: here its top right corner.
  const box = await card.boundingBox();
  await page.mouse.click(box!.x + box!.width - 12, box!.y + 12);
  await page.waitForURL(new RegExp(`/drafts/${appeal}$`));
  await expect(
    page.getByRole("heading", { level: 1, name: "Appeal" }),
  ).toBeVisible();
});
