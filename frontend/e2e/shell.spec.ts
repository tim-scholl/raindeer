import { expect, test, type Page } from "@playwright/test";

import { expectNoSeriousViolations, signInTo } from "./support";

/** No element extends past the viewport; a failure names the elements. */
async function expectNoOverflow(page: Page) {
  const overflowing = await page.evaluate(() =>
    [...document.querySelectorAll("body *")]
      .filter((e) => e.getBoundingClientRect().right > innerWidth)
      .map((e) => `${e.tagName.toLowerCase()}.${e.getAttribute("class")}`),
  );
  expect(overflowing).toEqual([]);
}

// `RAINDEER_SCREENSHOTS=1 just e2e shell` also saves the shell's screenshots (10.2's names, task 10.15).
const SCREENSHOTS = process.env.RAINDEER_SCREENSHOTS === "1";
const device = {
  "side bar": "desktop",
  rail: null,
  "mobile bar": "mobile",
} as const;

// The side bar from 1024 px, the icon rail from 768 px, the mobile bar below (task 10.2).
const layouts = [
  { width: 1280, layout: "side bar" },
  { width: 900, layout: "rail" },
  { width: 360, layout: "mobile bar" },
] as const;

test("the shell on Now: side bar, rail and mobile bar, in both themes", async ({
  page,
}) => {
  test.setTimeout(120_000);
  await signInTo(page, "/now");
  const nav = page.getByRole("navigation", { name: "Main" });

  for (const colorScheme of ["light", "dark"] as const)
    for (const { width, layout } of layouts) {
      await test.step(`${layout}, ${colorScheme}, ${width} px`, async () => {
        await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
        await page.setViewportSize({ width, height: 800 });
        await expect(
          page.getByRole("heading", { level: 1, name: "Now" }),
        ).toBeVisible();
        await expect(nav.getByRole("link", { name: "Now" })).toHaveAttribute(
          "aria-current",
          "page",
        );
        const account = nav.getByRole("button", { name: "Account" });
        const more = nav.getByRole("button", { name: "More" });
        const tagline = nav.getByText("Know what you are entitled to.");

        if (layout === "side bar") {
          await expect(tagline).toBeVisible();
          await expect(account).toBeVisible();
          await expect(more).toBeHidden();
        } else if (layout === "rail") {
          await expect(
            nav.getByRole("img", { name: "rAIndeer" }),
          ).toBeVisible();
          await expect(tagline).toBeHidden();
          await expect(account).toBeVisible();
          await expect(more).toBeHidden();
        } else {
          await expect(page.getByRole("banner")).toBeVisible();
          await expect(
            nav.getByRole("link", { name: "Benefits" }),
          ).toBeHidden();
          await expect(account).toBeHidden();
          await expect(more).toBeVisible();
        }
        await expectNoSeriousViolations(page);
        await expectNoOverflow(page);
        if (SCREENSHOTS && device[layout])
          await page.screenshot({
            path: `../docs/tasks/screenshots/10.2-now-${device[layout]}-${colorScheme}.png`,
            animations: "disabled",
          });

        // The user menu, or the "More" sheet on a phone; Escape closes it and focus returns.
        const trigger = layout === "mobile bar" ? more : account;
        await trigger.click();
        const panel = page.getByRole("dialog", {
          name: layout === "mobile bar" ? "More" : "Account",
        });
        await expect(
          panel.getByRole("link", { name: "Your file" }),
        ).toBeVisible();
        await expect(
          panel.getByRole("link", { name: "Settings" }),
        ).toBeVisible();
        await expect(
          panel.getByRole("radiogroup", { name: "Appearance" }),
        ).toBeVisible();
        await expect(
          panel.getByRole("button", { name: "Sign out" }),
        ).toBeVisible();
        await expectNoSeriousViolations(page);
        await expectNoOverflow(page);
        await page.keyboard.press("Escape");
        await expect(panel).toBeHidden();
        await expect(trigger).toBeFocused();
        // The sheet's own close button, on top of its sticky header, closes it by pointer too.
        if (layout === "mobile bar") {
          await trigger.click();
          await panel.getByRole("button", { name: "Close" }).click();
          await expect(panel).toBeHidden();
        }
      });
    }
});

test("the skip link comes first, then the navigation", async ({ page }) => {
  await signInTo(page, "/now");
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.keyboard.press("Tab");
  const skip = page.getByRole("link", { name: "Skip to content" });
  await expect(skip).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(
    page.getByRole("navigation", { name: "Main" }).getByRole("link", {
      name: "Now",
    }),
  ).toBeFocused();
});

test("the side bar's indicator moves to the entry of the page", async ({
  page,
}) => {
  await signInTo(page, "/now");
  await page.setViewportSize({ width: 1280, height: 800 });
  const nav = page.getByRole("navigation", { name: "Main" });
  // The indicator is the only aria-hidden element placed with an inline transform.
  const indicatorTop = () =>
    nav.evaluate((element) => {
      const mark = [
        ...element.querySelectorAll<HTMLElement>("[aria-hidden]"),
      ].find((e) => e.style.transform);
      return mark?.getBoundingClientRect().top;
    });
  const top = async (name: string) =>
    (await nav.getByRole("link", { name }).boundingBox())!.y;

  await expect.poll(indicatorTop).toBe(await top("Now"));
  await nav.getByRole("link", { name: "Documents" }).click();
  await page.waitForURL(/\/documents$/);
  await expect(nav.getByRole("link", { name: "Documents" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  await expect.poll(indicatorTop).toBe(await top("Documents"));
});

// The shell's parts on the component page, closed (10.2's names; open ones are checked on Now).
test("the shell's parts on the component page", async ({ page }) => {
  test.skip(!SCREENSHOTS, "only takes screenshots");
  for (const colorScheme of ["light", "dark"] as const)
    for (const [name, width] of [
      ["desktop", 1280],
      ["mobile", 360],
    ] as const) {
      await page.setViewportSize({ width, height: 800 });
      await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
      await page.goto("/styleguide");
      // The id is the heading's; the section is the region it names.
      await page
        .getByRole("region", { name: "Shell", exact: true })
        .screenshot({
          path: `../docs/tasks/screenshots/10.2-styleguide-${name}-${colorScheme}.png`,
          animations: "disabled",
        });
    }
});
