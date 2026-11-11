import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

// Task 10.1 on the component page, which needs no sign-in and exists in `next dev` only.
const PAGE = "/styleguide";

// The tokens' --background (globals.css): the cool neutral and the deck's navy.
const LIGHT_GROUND = "rgb(243, 243, 248)";
const DARK_GROUND = "rgb(22, 24, 38)";

const ground = (page: Page) =>
  page.evaluate(() => getComputedStyle(document.body).backgroundColor);

test.describe("the theme, rendered by the server", () => {
  // Without JavaScript only the server's HTML and the CSS decide: what shows is the first paint.
  test.use({ javaScriptEnabled: false });

  for (const [colorScheme, expected] of [
    ["light", LIGHT_GROUND],
    ["dark", DARK_GROUND],
  ] as const) {
    test(`follows a ${colorScheme} system without a cookie`, async ({
      page,
    }) => {
      await page.emulateMedia({ colorScheme });
      await page.goto(PAGE);
      expect(await page.locator("html").getAttribute("data-theme")).toBeNull();
      expect(await ground(page)).toBe(expected);
    });
  }

  for (const [theme, system, expected] of [
    ["dark", "light", DARK_GROUND],
    ["light", "dark", LIGHT_GROUND],
  ] as const) {
    test(`takes the cookie's ${theme} over a ${system} system`, async ({
      page,
      context,
      baseURL,
    }) => {
      await context.addCookies([
        { name: "raindeer_theme", value: theme, url: baseURL! },
      ]);
      await page.emulateMedia({ colorScheme: system });
      await page.goto(PAGE);
      await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
      expect(await ground(page)).toBe(expected);
    });
  }
});

test("the switch changes the theme now and for the next load", async ({
  page,
}) => {
  await page.emulateMedia({ colorScheme: "light" });
  await page.goto(PAGE);
  // The page header's switch; the shell's account previews (10.2) have their own.
  const header = page.getByRole("banner");
  await header.getByRole("radio", { name: "Dark" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  expect(await ground(page)).toBe(DARK_GROUND);
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await header.getByRole("radio", { name: "System" }).click();
  await page.reload();
  expect(await page.locator("html").getAttribute("data-theme")).toBeNull();
  expect(await ground(page)).toBe(LIGHT_GROUND);
});

/**
 * Everything that moves: each transition with a duration on a property other than opacity, and
 * each running animation's keyframes that change anything but opacity.
 */
function motion(page: Page) {
  return page.evaluate(() => {
    const found: string[] = [];
    const name = (e: Element) =>
      `${e.tagName.toLowerCase()}.${(e.getAttribute("class") ?? "").slice(0, 40)}`;
    for (const element of document.querySelectorAll("body *"))
      for (const pseudo of [null, "::before", "::after"]) {
        const style = getComputedStyle(element, pseudo);
        const durations = style.transitionDuration.split(",").map(parseFloat);
        style.transitionProperty.split(",").forEach((property, i) => {
          const duration = durations[i % durations.length];
          if (duration > 0 && property.trim() !== "opacity")
            found.push(`transition ${property.trim()} on ${name(element)}`);
        });
      }
    const timing = new Set(["offset", "computedOffset", "easing", "composite"]);
    for (const animation of document.getAnimations()) {
      const effect = animation.effect as KeyframeEffect | null;
      for (const frame of effect?.getKeyframes() ?? [])
        for (const property of Object.keys(frame))
          if (!timing.has(property) && property !== "opacity")
            found.push(
              `animation ${(animation as CSSAnimation).animationName} ${property} on ${name(effect!.target!)}`,
            );
    }
    return found;
  });
}

/** Hovers a button, starts a card's entrance and shows the spinners and skeletons. */
async function setInMotion(page: Page) {
  await page.goto(PAGE);
  await page.getByRole("button", { name: "Primary" }).first().hover();
  await page.getByRole("button", { name: "Play the entrance" }).first().click();
}

test("without a preference, the page has motion to turn off", async ({
  page,
}) => {
  await setInMotion(page);
  expect((await motion(page)).length).toBeGreaterThan(0);
});

test("reduced motion leaves only opacity changes", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await setInMotion(page);
  expect(await motion(page)).toEqual([]);
});

test("figures are tabular in columns only", async ({ page }) => {
  await page.goto(PAGE);
  const numeric = (selector: string) =>
    page
      .locator(selector)
      .first()
      .evaluate((e) => getComputedStyle(e).fontVariantNumeric);
  expect(await numeric("html")).toBe("normal");
  expect(await numeric("p:has-text('In running text')")).toBe("normal");
  expect(await numeric("table:has(caption:has-text('In a column')) td")).toBe(
    "tabular-nums",
  );
});

test("next dev shows no development indicator", async ({ page }) => {
  await page.goto(PAGE);
  // Next's overlay keeps its portal for errors; the indicator would be its logo button.
  const indicator = await page.evaluate(() => {
    const root = document.querySelector("nextjs-portal")?.shadowRoot;
    return (
      root?.querySelectorAll("[data-next-mark], [data-nextjs-dev-tools-button]")
        .length ?? 0
    );
  });
  expect(indicator).toBe(0);
});

for (const [colorScheme, width] of [
  ["light", 1280],
  ["dark", 1280],
  ["light", 360],
  ["dark", 360],
] as const)
  test(`the component page has no serious axe violation, ${colorScheme} at ${width} px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 800 });
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await page.goto(PAGE);
    const { violations } = await new AxeBuilder({ page }).analyze();
    expect(
      violations
        .filter((v) => v.impact === "serious" || v.impact === "critical")
        .map(
          (v) =>
            `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`,
        ),
    ).toEqual([]);
  });
