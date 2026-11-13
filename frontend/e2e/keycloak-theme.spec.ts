import { expect, test, type Browser } from "@playwright/test";

import {
  expectNoOverflow,
  expectNoSeriousViolations,
  screenshotDir,
} from "./support";

// `RAINDEER_SCREENSHOTS=1 just e2e keycloak-theme` also saves the task's screenshots (task 10.10).
const SCREENSHOTS = process.env.RAINDEER_SCREENSHOTS === "1";

const APP = "http://localhost:3100";
const KEYCLOAK = "http://localhost:8080";

const sizes = [
  { device: "desktop", width: 1280, height: 900 },
  { device: "mobile", width: 360, height: 780 },
] as const;

const languages = ["en", "fi", "sv"] as const;
type Language = (typeof languages)[number];

/**
 * The pages of the `raindeer` login theme the journey reaches (ADR-0030), each with its h1. The
 * sign-in and registration pages are reached as the app reaches them, through its login route.
 */
const pages: Record<string, { url: string; title: Record<Language, string> }> =
  {
    "sign-in": {
      url: `${APP}/auth/login`,
      title: { en: "Sign in", fi: "Kirjaudu sisään", sv: "Logga in" },
    },
    register: {
      url: `${APP}/auth/login?register=1`,
      title: { en: "Create an account", fi: "Luo tili", sv: "Skapa ett konto" },
    },
    logout: {
      url: `${KEYCLOAK}/realms/raindeer/protocol/openid-connect/logout?client_id=raindeer-web`,
      title: { en: "Sign out", fi: "Kirjaudu ulos", sv: "Logga ut" },
    },
    error: {
      url: `${KEYCLOAK}/realms/raindeer/protocol/openid-connect/auth?client_id=no-such-client&response_type=code&redirect_uri=x`,
      title: {
        en: "Something went wrong",
        fi: "Jokin meni vikaan",
        sv: "Något gick fel",
      },
    },
  };

/** A browser asking for `language` first: the app and Keycloak both take it from Accept-Language. */
async function contextIn(browser: Browser, language: Language) {
  const context = await browser.newContext({ locale: `${language}-FI` });
  const page = await context.newPage();
  // Subresources only: the navigation itself passes through the app's login route.
  const foreign: string[] = [];
  page.on("request", (request) => {
    if (
      !request.isNavigationRequest() &&
      new URL(request.url()).origin !== KEYCLOAK
    )
      foreign.push(request.url());
  });
  return { context, page, foreign };
}

for (const language of languages)
  test(`the Keycloak pages carry the theme in ${language}, in both schemes at 1280 and 360 px`, async ({
    browser,
  }) => {
    test.setTimeout(180_000);
    const { context, page, foreign } = await contextIn(browser, language);

    for (const [name, { url, title }] of Object.entries(pages)) {
      await page.goto(url);
      await expect(page).toHaveURL(/localhost:8080\/realms\/raindeer\//);
      await expect(
        page.getByRole("heading", { level: 1, name: title[language] }),
      ).toBeVisible();
      await expect(page.locator("html")).toHaveAttribute("lang", language);
      await expect(page.locator("#kc-header-wrapper")).toHaveText("rAIndeer");
      if (name === "register")
        await expect(page.locator("#raindeer-demo-notice")).toBeVisible();

      for (const colorScheme of ["light", "dark"] as const)
        for (const { device, width, height } of sizes)
          await test.step(`${name}, ${colorScheme}, ${width} px`, async () => {
            await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
            await page.setViewportSize({ width, height });
            await expectNoSeriousViolations(page);
            if (device === "mobile") await expectNoOverflow(page);
            // Every page in English; the other languages on the desktop, light.
            const shot =
              language === "en" ||
              (device === "desktop" && colorScheme === "light");
            if (SCREENSHOTS && shot) {
              const full = await page.evaluate(
                () => document.documentElement.scrollHeight,
              );
              await page.setViewportSize({
                width,
                height: Math.max(height, full),
              });
              const screen = language === "en" ? name : `${name}-${language}`;
              await page.screenshot({
                path: `${screenshotDir}/10.10-${screen}-${device}-${colorScheme}.png`,
                animations: "disabled",
              });
            }
          });
    }

    expect(foreign).toEqual([]);
    await context.close();
  });

test("the card enters with a rise, and with reduced motion only fades", async ({
  page,
}) => {
  const card = page.locator(".pf-v5-c-login__main");
  const animation = () =>
    card.evaluate((element) => getComputedStyle(element).animationName);

  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.goto(`${APP}/auth/login`);
  expect(await animation()).toBe("rd-rise");

  await page.emulateMedia({ reducedMotion: "reduce" });
  expect(await animation()).toBe("rd-fade");
});
