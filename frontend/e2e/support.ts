import { readFileSync } from "node:fs";
import { parseEnv } from "node:util";

import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Request } from "@playwright/test";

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

/**
 * Where `RAINDEER_SCREENSHOTS=1` saves screenshots. `RAINDEER_SCREENSHOTS_DIR` points a pass over
 * all screens elsewhere, so it doesn't overwrite the signed-off ones (10.13b).
 */
export const screenshotDir =
  process.env.RAINDEER_SCREENSHOTS_DIR || "../docs/tasks/screenshots";

/**
 * Fills Keycloak's sign-in form as a test user, `aino.testi` unless named; the email address is
 * the username (ADR-0030). The realm's test users share one password.
 */
export async function signIn(page: Page, email = "aino.testi@example.com") {
  await page.getByLabel("Email", { exact: true }).fill(email);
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

/**
 * Every animation on the document's clock has ended, its delay included (a staggered entrance
 * still waiting counts as running). Scroll-driven ones (`motion-scroll`) run on the scroll's.
 * After the load event: before its stylesheets a page has no animation yet.
 */
export async function settled(page: Page) {
  await page.waitForLoadState("load");
  await page.waitForFunction(
    () =>
      document
        .getAnimations()
        .every(
          (a) =>
            !(a.timeline instanceof DocumentTimeline) ||
            a.playState !== "running",
        ),
    undefined,
    { timeout: 5_000 },
  );
}

export async function expectNoSeriousViolations(page: Page) {
  // A known transient (ADR-0032, Consequences): after a client navigation the document has no
  // title until the page transition has run, about 400 ms, and Next's route announcer reads the
  // h1 instead. A page that never gets its title still fails here, after 5 s.
  await page.waitForFunction(() => document.title !== "", undefined, {
    timeout: 5_000,
  });
  // A sheet fading in has its colours half-mixed; axe would read the contrast mid-animation.
  await settled(page);
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(
    violations
      .filter((v) => v.impact === "serious" || v.impact === "critical")
      // The elements too, so a failure says where.
      .map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(" | ")}`),
  ).toEqual([]);
}

/**
 * No element extends past a 360 px viewport; a failure names the elements. A table in a box
 * that scrolls sideways doesn't count: the What if result's month tables sit in their own
 * focusable box (tables are exempt from reflow, WCAG 1.4.10). Only tables: a box with
 * `overflow-y: auto`, like the chat's thread, computes `overflow-x: auto` too, and everything in
 * it would pass.
 */
export async function expectNoOverflow(page: Page) {
  const overflowing = await page.evaluate(() => {
    const scrolls = (e: Element) =>
      ["auto", "scroll"].includes(getComputedStyle(e).overflowX);
    const inScrolledTable = (e: Element) => {
      const table = e.closest("table");
      if (!table) return false;
      for (let p = table.parentElement; p; p = p.parentElement)
        if (scrolls(p)) return true;
      return false;
    };
    return [...document.querySelectorAll("body *")]
      .filter((e) => e.getBoundingClientRect().right > innerWidth)
      .filter((e) => !inScrolledTable(e))
      .map((e) => `${e.tagName.toLowerCase()}.${e.getAttribute("class")}`);
  });
  expect(overflowing).toEqual([]);
}

/** A page of the app behind sign-in, whose queries refetch; not the public or standalone pages. */
const isAppScreen = (url: URL) =>
  url.origin === "http://localhost:3100" &&
  !/^\/($|offline$|auth\/)/.test(url.pathname);

/**
 * A settled screen starts no animation or transition when its data is fetched again (ADR-0032:
 * nothing runs on every refetch). The app's queries refetch when the window regains focus, which
 * TanStack Query learns from `visibilitychange`; the check waits for those responses' bodies,
 * then for two frames. On an app screen a refetch must happen, or the check would prove nothing.
 */
export async function expectNoMotionOnRefetch(page: Page) {
  // The pointer where the last click left it hovers whatever a layer lays under it, later and on
  // its own time; in the corner, its hover ends before `settled`.
  await page.mouse.move(0, 0);
  // `animationstart` fires when a delay ends: a staggered entrance would count as a new one.
  await settled(page);
  await page.evaluate(() => {
    const started: string[] = [];
    const record = (event: AnimationEvent | TransitionEvent) => {
      const target = event.target as Element;
      const what =
        "animationName" in event ? event.animationName : event.propertyName;
      started.push(
        `${what} on ${target.tagName.toLowerCase()}.${target.getAttribute("class")}`,
      );
    };
    document.addEventListener("animationstart", record, true);
    document.addEventListener("transitionstart", record, true);
    (window as unknown as { __motion: object }).__motion = {
      started,
      stop: () => {
        document.removeEventListener("animationstart", record, true);
        document.removeEventListener("transitionstart", record, true);
      },
    };
  });
  const requests: Request[] = [];
  const onRequest = (request: Request) => {
    if (new URL(request.url()).pathname.startsWith("/api/"))
      requests.push(request);
  };
  page.on("request", onRequest);
  await page.evaluate(
    () =>
      new Promise((resolve) => {
        window.dispatchEvent(new Event("visibilitychange"));
        setTimeout(resolve, 0);
      }),
  );
  page.off("request", onRequest);
  if (isAppScreen(new URL(page.url())))
    expect(requests.length, "a refetch on focus").toBeGreaterThan(0);
  // Bodies read, not just headers: the data reaches React only after that.
  await expect(async () => {
    await Promise.all(
      requests.map(async (request) => (await request.response())?.finished()),
    );
  }).toPass({ timeout: 10_000 });
  const started = await page.evaluate(
    () =>
      new Promise<string[]>((resolve) =>
        requestAnimationFrame(() =>
          requestAnimationFrame(() => {
            const motion = (
              window as unknown as {
                __motion: { started: string[]; stop: () => void };
              }
            ).__motion;
            motion.stop();
            resolve(motion.started);
          }),
        ),
      ),
  );
  expect(started).toEqual([]);
}

const screenSizes = [
  { device: "desktop", width: 1280, height: 900 },
  { device: "mobile", width: 360, height: 780 },
] as const;

type Device = (typeof screenSizes)[number]["device"];

/**
 * A screen at 1280 and 360 px in both themes with reduced motion (the screen rule): no motion on
 * a refetch, axe, no overflow on a phone, and with `RAINDEER_SCREENSHOTS=1` and a `shot` its
 * screenshots as `<screenshotDir>/<shot>-<device>-<scheme>.png`. `fullPage`: the desktop
 * shot at its viewport, for a page sized to it (the original's frame, 10.16), which a stretched
 * viewport would grow. `devices`: a layer that exists at one width only (the user menu).
 */
export async function checkScreen(
  page: Page,
  step: string,
  shot?: string,
  {
    fullPage = false,
    devices = ["desktop", "mobile"],
  }: { fullPage?: boolean; devices?: Device[] } = {},
) {
  await expectNoMotionOnRefetch(page);
  for (const colorScheme of ["light", "dark"] as const)
    for (const { device, width, height } of screenSizes.filter((size) =>
      devices.includes(size.device),
    ))
      await test.step(`${step}, ${colorScheme}, ${width} px`, async () => {
        await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
        await page.setViewportSize({ width, height });
        await expectNoSeriousViolations(page);
        if (device === "mobile") await expectNoOverflow(page);
        if (shot && process.env.RAINDEER_SCREENSHOTS === "1") {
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
            path: `${screenshotDir}/${shot}-${device}-${colorScheme}.png`,
            animations: "disabled",
            fullPage: desktopPage,
          });
        }
      });
  await resetMedia(page);
}

/**
 * The light theme at 1280 px and the project's motion setting, which the reduced-motion project
 * keeps throughout. (A file's own `test.use({ reducedMotion })` isn't in `project.use`.)
 */
export async function resetMedia(page: Page) {
  await page.emulateMedia({
    colorScheme: "light",
    reducedMotion: test.info().project.use.reducedMotion ?? null,
  });
  await page.setViewportSize({ width: 1280, height: 720 });
}

/** The current page as `checkScreen` checks it, without screenshots. */
export const check = (page: Page) =>
  checkScreen(page, new URL(page.url()).pathname);

/** One answer of a persona file (`evals/personas/*.yaml`), as `aleksi-onboarding.json` holds it. */
export type PersonaAnswer = {
  key: string;
  value: { type: string; value: unknown };
};

type CatalogQuestion = {
  fact_key: string;
  show_if: { fact_key: string; in?: string[]; answered?: boolean } | null;
};

/** The text a field takes for an answer: a code, a number, an ISO date or euros ("780"). */
function fieldText(answer: PersonaAnswer["value"]): string {
  switch (answer.type) {
    case "money":
      return String((answer.value as { cents: number }).cents / 100);
    case "boolean":
      return answer.value ? "yes" : "no";
    default:
      return String(answer.value);
  }
}

/**
 * Answers onboarding with a persona's own answers, in the catalog's order: a question the persona
 * answered gets its answer, one it didn't is skipped (its optional questions only). Which
 * questions are asked follows the catalog's `show_if`, as the screen does. Each input kind is
 * checked the first time it shows.
 */
export async function answerOnboardingAs(page: Page, persona: PersonaAnswer[]) {
  const answers = new Map(persona.map((a) => [a.key, a.value]));
  const catalog = await api(page, "/v1/catalog");
  const questions: CatalogQuestion[] = catalog.body.onboarding.sections.flatMap(
    (section: { questions: CatalogQuestion[] }) => section.questions,
  );
  const names: { code: string; fi: string }[] = JSON.parse(
    readFileSync("src/app/(app)/onboarding/municipalities.json", "utf8"),
  );
  const checked = new Set<string>();
  // Keys the story answered: the persona's others would be dropped without a word.
  const used = new Set<string>();
  const counter = page.getByText(/^Question \d+ of/);
  await expect(counter).toBeVisible();
  for (const question of questions) {
    const rule = question.show_if;
    const given = rule && answers.get(rule.fact_key);
    const asked =
      !rule ||
      (rule.answered
        ? given !== undefined
        : given?.type === "code" && rule.in!.includes(given.value as string));
    if (!asked) continue;
    const progress = await counter.textContent();
    const answer = answers.get(question.fact_key);
    const main = page.locator("main");
    const kind =
      question.fact_key === "housing.municipality"
        ? "municipality"
        : (answer?.type ?? "skipped");
    if (!checked.has(kind)) {
      checked.add(kind);
      await check(page);
    }
    if (!answer) {
      await page.getByRole("button", { name: "Skip", exact: true }).click();
    } else {
      used.add(question.fact_key);
      const text = fieldText(answer);
      if (
        ["code", "boolean"].includes(answer.type) &&
        (await main.getByRole("radio").count())
      )
        await main.locator(`input[type=radio][value="${text}"]`).check();
      else if (question.fact_key === "housing.municipality")
        await main
          .locator("input[type=text]")
          .fill(municipalityName(names, text));
      else if (answer.type === "date")
        await main.locator("input[type=date]").fill(text);
      else await main.locator("input[type=text]").fill(text);
      await page.getByRole("button", { name: "Next", exact: true }).click();
    }
    // The next question, or the checklist after the last.
    await expect(
      page
        .getByRole("heading", { name: "Bring your documents" })
        .or(counter.filter({ hasNotText: progress! })),
    ).toBeVisible();
  }
  expect(
    persona.map((a) => a.key).filter((key) => !used.has(key)),
    "persona answers the catalog never asked",
  ).toEqual([]);
}

function municipalityName(names: { code: string; fi: string }[], code: string) {
  const found = names.find((m) => m.code === code);
  if (!found) throw new Error(`no municipality ${code} in municipalities.json`);
  return found.fi;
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
