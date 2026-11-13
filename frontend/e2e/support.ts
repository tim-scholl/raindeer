import { readFileSync } from "node:fs";
import { parseEnv } from "node:util";

import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

// Only this value from infra/compose/.env (as for `just token`); the rest stays out of the run.
function testUserPassword(): string | undefined {
  try {
    return parseEnv(readFileSync("../infra/compose/.env", "utf8"))
      .KEYCLOAK_TEST_USER_PASSWORD;
  } catch {
    return process.env.KEYCLOAK_TEST_USER_PASSWORD;
  }
}
export const password = testUserPassword();

/** Fills Keycloak's sign-in form as the test user; the email address is the username (ADR-0030). */
export async function signIn(page: Page) {
  await page
    .getByLabel("Email", { exact: true })
    .fill("aino.testi@example.com");
  await page.getByLabel("Password", { exact: true }).fill(password!);
  await page.getByRole("button", { name: "Sign in" }).click();
}

/**
 * Keycloak's logout confirmation (the session keeps no ID token, ADR-0026), in whichever of the
 * theme's languages Keycloak picked.
 */
export const confirmSignOut = (page: Page) =>
  page
    .getByRole("button", { name: /^(Sign out|Kirjaudu ulos|Logga ut)$/ })
    .click();

/** A new user's deal screen, accepted after signing in: it leads to onboarding, then to `path`. */
export async function acceptDeal(page: Page, path: string) {
  await page.getByRole("button", { name: "Continue" }).click();
  await page.waitForURL(/\/onboarding$/);
  await page.goto(path);
}

/** A request to the API through the app's proxy, with the page's session. */
export const api = (page: Page, path: string, init?: RequestInit) =>
  page.evaluate(
    async ({ path, init }) => {
      const response = await fetch(`/api${path}`, init);
      return { status: response.status, body: await response.json() };
    },
    { path, init },
  );

/** From the landing page (ADR-0030), its "Sign in" to Keycloak's form, filled as the test user. */
export async function signInFromLanding(page: Page) {
  await page.goto("/");
  await page.getByRole("link", { name: "Sign in" }).first().click();
  await signIn(page);
}

/**
 * Starts on the landing page, signs in and goes on to `path`; a new user accepts the deal screen
 * first. Sign-in from there lands on Now.
 */
export async function signInTo(page: Page, path: string) {
  await signInFromLanding(page);
  await page.waitForURL(/\/(welcome|now)$/);
  if (page.url().endsWith("/welcome")) await acceptDeal(page, path);
  else if (path !== "/now") await page.goto(path);
}

export async function expectNoSeriousViolations(page: Page) {
  // A known transient (ADR-0032, Consequences): after a client navigation the document has no
  // title until the page transition has run, about 400 ms, and Next's route announcer reads the
  // h1 instead. A page that never gets its title still fails here, after 5 s.
  await page.waitForFunction(() => document.title !== "", undefined, {
    timeout: 5_000,
  });
  // A sheet fading in has its colours half-mixed; axe would read the contrast mid-animation.
  await page.waitForFunction(
    () => document.getAnimations().every((a) => a.playState !== "running"),
    undefined,
    { timeout: 5_000 },
  );
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(
    violations
      .filter((v) => v.impact === "serious" || v.impact === "critical")
      // The elements too, so a failure says where.
      .map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(" | ")}`),
  ).toEqual([]);
}

/** No element extends past a 360 px viewport; a failure names the elements. */
export async function expectNoOverflow(page: Page) {
  const overflowing = await page.evaluate(() =>
    [...document.querySelectorAll("body *")]
      .filter((e) => e.getBoundingClientRect().right > innerWidth)
      .map((e) => `${e.tagName.toLowerCase()}.${e.getAttribute("class")}`),
  );
  expect(overflowing).toEqual([]);
}

const screenSizes = [
  { device: "desktop", width: 1280, height: 900 },
  { device: "mobile", width: 360, height: 780 },
] as const;

/**
 * A screen at 1280 and 360 px in both themes with reduced motion (the screen rule): axe, no
 * overflow on a phone, and with `RAINDEER_SCREENSHOTS=1` its screenshots as
 * `docs/tasks/screenshots/<shot>-<device>-<scheme>.png`.
 */
export async function checkScreen(page: Page, step: string, shot: string) {
  for (const colorScheme of ["light", "dark"] as const)
    for (const { device, width, height } of screenSizes)
      await test.step(`${step}, ${colorScheme}, ${width} px`, async () => {
        await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
        await page.setViewportSize({ width, height });
        await expectNoSeriousViolations(page);
        if (device === "mobile") await expectNoOverflow(page);
        if (process.env.RAINDEER_SCREENSHOTS === "1") {
          // The whole page in one viewport, so the fixed side bar and mobile bar sit where they do.
          const full = await page.evaluate(
            () => document.documentElement.scrollHeight,
          );
          await page.setViewportSize({ width, height: Math.max(height, full) });
          await page.screenshot({
            path: `../docs/tasks/screenshots/${shot}-${device}-${colorScheme}.png`,
            animations: "disabled",
          });
        }
      });
  await page.emulateMedia({ colorScheme: "light", reducedMotion: null });
  await page.setViewportSize({ width: 1280, height: 720 });
}

/** axe at desktop and phone width, and no horizontal scrolling at 360 px. */
export async function check(page: Page) {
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
export async function answerOnboarding(page: Page) {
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
