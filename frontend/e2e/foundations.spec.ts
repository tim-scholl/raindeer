import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { expectNoOverflow, screenshotDir } from "./support";

// Tasks 10.1 and 10.14 on the component page, which needs no sign-in and exists in `next dev`
// only.
const PAGE = "/styleguide";

// `RAINDEER_SCREENSHOTS=1 just e2e foundations` also saves the component page's screenshots.
const SCREENSHOTS = process.env.RAINDEER_SCREENSHOTS === "1";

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

/**
 * Starts every motion utility of ADR-0032 by its replay control, then hovers a card that lifts;
 * the page's spinners and skeletons run by themselves. Returns what every animation changed
 * meanwhile, sampled frame by frame: a short one (a row leaving, then removed) may be over
 * before a single read under a loaded run.
 */
async function setInMotion(page: Page) {
  await page.goto(PAGE);
  const seen = await sampleAnimations(page);
  for (const name of [
    "Play the entrance",
    "Play the stagger",
    "Play the reveal",
    "Light the antler tips",
    "Play the leave",
    "Complete a step",
  ])
    await page.getByRole("button", { name }).first().click();
  await page
    .getByRole("link", { name: /Hover or focus it/ })
    .first()
    .hover();
  return seen;
}

test("without a preference, the page has motion to turn off", async ({
  page,
}) => {
  await setInMotion(page);
  expect((await motion(page)).length).toBeGreaterThan(0);
});

test("reduced motion leaves only opacity changes", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const seen = await setInMotion(page);
  expect(await motion(page)).toEqual([]);
  // Sampled: `name | where | properties`, each changing opacity or nothing at all.
  expect(
    (await seen()).filter((entry) => !/\| (opacity)?$/.test(entry)),
  ).toEqual([]);
});

// ADR-0032's utilities by the keyframes they run; each must be seen moving without the
// preference, so the reduced-motion check below can't pass by finding nothing.
test("every motion utility moves without a preference", async ({ page }) => {
  const seen = await setInMotion(page);
  expect((await motion(page)).join("\n")).toContain("transition translate"); // motion-lift
  const sampled = (await seen()).join("\n");
  for (const [keyframes, property] of [
    ["rise", "translate"], // motion-enter and motion-stagger
    ["unfold", "clipPath"], // motion-reveal
    ["tip-light", "scale"], // the logo's antler tips
    ["leave", "gridTemplateRows"], // motion-leave, a row leaving a list
    ["pop", "scale"], // motion-pop, a step completing
    ["grow", "scale"], // motion-grow, its part of the bar
  ])
    expect(sampled).toMatch(
      new RegExp(`^${keyframes} \\| .* \\| .*\\b${property}\\b`, "m"),
    );
});

/**
 * Collects, frame by frame, what every running animation changes: `name | where | properties`.
 * A page transition's pseudo-elements live only while it runs, so they are sampled, not read once.
 * A zero-length effect changes nothing over time; `mixBlendMode` is how a cross-fade's two
 * opacities add up, not a movement.
 */
async function sampleAnimations(page: Page) {
  await page.evaluate(() => {
    const seen = new Set<string>();
    (window as unknown as { seen: Set<string> }).seen = seen;
    const still = new Set([
      "offset",
      "computedOffset",
      "easing",
      "composite",
      "mixBlendMode",
    ]);
    const tick = () => {
      for (const animation of document.getAnimations()) {
        const effect = animation.effect as KeyframeEffect | null;
        if (!effect || !Number(effect.getTiming().duration)) continue;
        const properties = new Set(
          effect
            .getKeyframes()
            .flatMap((frame) => Object.keys(frame))
            .filter((property) => !still.has(property)),
        );
        const name = (animation as CSSAnimation).animationName ?? "transition";
        const where = effect.pseudoElement ?? effect.target?.tagName;
        seen.add(`${name} | ${where} | ${[...properties].sort().join(",")}`);
      }
      requestAnimationFrame(tick);
    };
    tick();
  });
  return () =>
    page.evaluate(() => [...(window as unknown as { seen: Set<string> }).seen]);
}

/** Opens the first document of the transition pages: a page transition and a shared element. */
async function navigate(page: Page) {
  await page.goto(`${PAGE}/transition/a`);
  const seen = await sampleAnimations(page);
  await page.getByRole("link", { name: /Kela decision/ }).click();
  await expect(
    page.getByRole("heading", { level: 1, name: "Housing allowance decision" }),
  ).toBeVisible();
  // The content is there; the transition's last frames are sampled until nothing runs.
  await page.waitForFunction(() =>
    document.getAnimations().every((a) => a.playState !== "running"),
  );
  return (await seen()).filter((entry) => entry.includes("::view-transition"));
}

test("a page transition moves without a preference", async ({ page }) => {
  const seen = (await navigate(page)).join("\n");
  // The new page rises as it fades in, and the shared element travels and resizes.
  expect(seen).toMatch(
    /page-in \| ::view-transition-new\(.+\) \| opacity,translate/,
  );
  expect(seen).toMatch(
    /::view-transition-group\(document-1-icon\) \| .*transform/,
  );
});

test("reduced motion leaves a page transition only its cross-fade", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const seen = await navigate(page);
  expect(seen.length).toBeGreaterThan(0);
  expect(seen.filter((entry) => !entry.endsWith("| opacity"))).toEqual([]);
});

// The font files as `next/font` serves them (the latin subset), not the family's full file:
// Manrope for headings and figures, Inter for the body (ADR-0032).
const typefaces = ["--font-manrope", "--font-inter"];

for (const family of typefaces)
  test(`${family} as served has ä, ö, å, the euro sign and tabular figures`, async ({
    page,
  }) => {
    await page.goto(PAGE);
    await page.evaluate(() => document.fonts.ready);
    const measured = await page.evaluate(async (family) => {
      // The variable, which the root layout sets, holds the family and next/font's metric
      // fallback (a local font, which would stand in for a missing glyph): only the family
      // itself is measured.
      const [face] = getComputedStyle(document.querySelector("h1")!)
        .getPropertyValue(family)
        .split(",");
      const probe = document.createElement("span");
      probe.style.fontSize = "40px";
      // Out of the flow, so its box is as wide as its text.
      probe.style.position = "absolute";
      document.body.append(probe);
      await document.fonts.load(`40px ${face}`);
      const width = (text: string, fallback: string, numeric = "normal") => {
        probe.style.fontFamily = `${face}, ${fallback}`;
        probe.style.fontVariantNumeric = numeric;
        probe.textContent = text;
        return probe.getBoundingClientRect().width;
      };
      // A glyph the file has is as wide whatever the fallback is; one it lacks takes the
      // fallback's width, and two unlike fallbacks then disagree (two named system fonts with
      // Latin and Cyrillic: the generic families have no Cyrillic here).
      const fromFile = (text: string) =>
        width(text, "'Courier New'") === width(text, "'Times New Roman'");
      const digits = (numeric: string) =>
        new Set(
          [..."0123456789"].map((d) => width(d, "'Courier New'", numeric)),
        ).size;
      const result = {
        missing: [..."äöåÄÖÅ€\u2212"].filter((glyph) => !fromFile(glyph)),
        // The control: a Cyrillic letter is not in the latin subset.
        controlFromFile: fromFile("Ж"),
        tabularWidths: digits("tabular-nums"),
        defaultWidths: digits("normal"),
      };
      probe.remove();
      return result;
    }, family);
    expect(measured.missing).toEqual([]);
    expect(measured.controlFromFile).toBe(false);
    expect(measured.tabularWidths).toBe(1);
    // The control: without tabular-nums the digits keep their own widths.
    expect(measured.defaultWidths).toBeGreaterThan(1);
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
    // An entrance still fading in has its colours half-mixed; the loading states loop and stay.
    await page.waitForFunction(() =>
      document
        .getAnimations()
        .every(
          (animation) =>
            animation.playState !== "running" ||
            animation.effect?.getComputedTiming().iterations === Infinity,
        ),
    );
    const { violations } = await new AxeBuilder({ page }).analyze();
    expect(
      violations
        .filter((v) => v.impact === "serious" || v.impact === "critical")
        .map(
          (v) =>
            `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`,
        ),
    ).toEqual([]);
    if (width === 360) await expectNoOverflow(page);
    if (SCREENSHOTS)
      await page.screenshot({
        path: `${screenshotDir}/10.1-styleguide-${width === 360 ? "mobile" : "desktop"}-${colorScheme}.png`,
        fullPage: true,
      });
  });
