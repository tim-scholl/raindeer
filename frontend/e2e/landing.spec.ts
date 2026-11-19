import { expect, test, type Page } from "@playwright/test";

import {
  expectNoOverflow,
  expectNoSeriousViolations,
  screenshotDir,
} from "./support";

// `RAINDEER_SCREENSHOTS=1 just e2e landing` also saves the task's screenshots (task 10.9).
const SCREENSHOTS = process.env.RAINDEER_SCREENSHOTS === "1";

const sizes = [
  { device: "desktop", width: 1280, height: 900 },
  { device: "mobile", width: 360, height: 780 },
] as const;

const TITLE = { level: 1, name: "Know what you're entitled to." } as const;

/** Every request the page makes to the API proxy from now on. */
function apiRequests(page: Page) {
  const urls: string[] = [];
  page.on("request", (request) => {
    if (new URL(request.url()).pathname.startsWith("/api/"))
      urls.push(request.url());
  });
  return urls;
}

// No session needed: the page is public (ADR-0030). The stack's Keycloak is only reached by the
// "Sign in" check.
test("signed out, / is the landing page, in both themes at 1280 and 360 px, with no API request", async ({
  page,
}) => {
  test.setTimeout(120_000);
  const requests = apiRequests(page);
  const response = await page.goto("/");
  // Rendered per request and never served from a cache across a sign-in or sign-out: the dev
  // server sent `no-cache` up to Next 16.3.6 and sends `no-store` from 16.4.5, as the production
  // build always has.
  expect(response?.headers()["cache-control"]).toMatch(/no-cache|no-store/);
  await expect(page.getByRole("heading", TITLE)).toBeVisible();
  await expect(page).toHaveTitle("rAIndeer – Know what you're entitled to");

  for (const colorScheme of ["light", "dark"] as const)
    for (const { device, width, height } of sizes)
      await test.step(`${colorScheme}, ${width} px`, async () => {
        // The sections hold half-faded while they scroll in; with reduced motion they are final.
        await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
        await page.setViewportSize({ width, height });
        await expect(page.getByRole("heading", TITLE)).toBeVisible();
        await expectNoSeriousViolations(page);
        if (device === "mobile") await expectNoOverflow(page);
        if (SCREENSHOTS) {
          const full = await page.evaluate(
            () => document.documentElement.scrollHeight,
          );
          await page.setViewportSize({ width, height: Math.max(height, full) });
          await page.screenshot({
            path: `${screenshotDir}/10.9-landing-${device}-${colorScheme}.png`,
            animations: "disabled",
          });
        }
      });

  // Every example card is marked as one.
  const examples = page.getByRole("region", { name: "An example case file" });
  await expect(examples.getByRole("article")).toHaveCount(3);
  for (const card of await examples.getByRole("article").all())
    await expect(card.getByText("Example", { exact: true })).toBeVisible();

  expect(requests).toEqual([]);
});

test("the sections rise as they scroll in, and are simply there with reduced motion", async ({
  page,
}) => {
  const section = page.getByRole("region", { name: "How it starts" });
  const scrollDriven = () =>
    section.evaluate(
      (element) =>
        element.getAnimations().filter(
          (animation) =>
            (animation as CSSAnimation).animationName === "rise" &&
            // TypeScript's DOM types have no ViewTimeline yet.
            animation.timeline?.constructor.name === "ViewTimeline",
        ).length,
    );

  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.goto("/");
  expect(await scrollDriven()).toBe(1);
  // The logo's antler tips light once, by time.
  expect(
    await page.evaluate(
      () =>
        document
          .getAnimations()
          .filter((a) => (a as CSSAnimation).animationName === "tip-light")
          .length,
    ),
  ).toBe(4);

  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.reload();
  expect(
    await section.evaluate((element) => element.getAnimations().length),
  ).toBe(0);
  await expect(section).toHaveCSS("opacity", "1");
});

test("the language switch renders the page again in the chosen language, with no API request", async ({
  page,
  context,
}) => {
  const requests = apiRequests(page);
  await page.goto("/");
  await page.getByRole("radio", { name: "Svenska" }).click();
  await expect(
    page.getByRole("heading", { level: 1, name: "Vet vad du har rätt till." }),
  ).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("lang", "sv");
  await expect(page.getByRole("radio", { name: "Svenska" })).toBeChecked();
  expect(
    (await context.cookies()).find((c) => c.name === "raindeer_locale")?.value,
  ).toBe("sv");

  // It holds on the next visit, as it will through sign-in.
  await page.reload();
  await expect(
    page.getByRole("heading", { level: 1, name: "Vet vad du har rätt till." }),
  ).toBeVisible();
  expect(requests).toEqual([]);
});

test("signed out, every other page still goes to sign-in with returnTo", async ({
  request,
}) => {
  const response = await request.get("/now", { maxRedirects: 0 });
  expect(response.status()).toBe(307);
  // Next sends a same-origin redirect's location as a path.
  expect(new URL(response.headers()["location"], response.url()).href).toBe(
    "http://localhost:3100/auth/login?returnTo=%2Fnow",
  );
});

test("Sign in leads from the landing page to Keycloak", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Sign in" }).first().click();
  await expect(page).toHaveURL(/localhost:8080\/realms\/raindeer\//);
});
