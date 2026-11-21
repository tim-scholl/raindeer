import { readFile } from "node:fs/promises";

import { expect, test, type Page } from "@playwright/test";

import { api, checkScreen, password, signIn } from "./support";

/**
 * Phase 13's quick wins on the demo's two later accounts, as `just demo` and `just demo-reset`
 * seed them: `eero.testi` with Aleksi's file after months of use (`evals/personas/late/aleksi.yaml`)
 * and `anna.testi` with Jari's (`evals/personas/jari.yaml`). Run against the demo:
 * `RAINDEER_E2E_REUSE_SERVER=1 just e2e quick-wins --project=default`.
 *
 * Eero's housing allowance opens its lineage (task 13.5); Jari's toimeentulotuki trace opens the
 * law's section with the diff to its other wordings (13.4), and his Timeline downloads the
 * calendar file (13.6). Dismissing a failed document writes, so the backend tests and Vitest
 * cover it. The checks only read: no command and no agent request reaches the API, so the files
 * stay as seeded and nothing is sent to a model.
 */

const main = (page: Page) => page.getByRole("main");

/** Every request to the API other than a read, recorded from here on. */
function writesTo(page: Page): string[] {
  const writes: string[] = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (request.method() !== "GET" && path.startsWith("/api/"))
      writes.push(`${request.method()} ${path}`);
  });
  return writes;
}

/** A file in use: sign-in goes straight to Now, past the deal screen and onboarding. */
async function signInAs(page: Page, email: string) {
  await page.goto("/");
  await page.getByRole("link", { name: "Sign in" }).first().click();
  await signIn(page, email);
  await page.waitForURL(/\/now$/);
}

async function open(page: Page, path: string, heading: string | RegExp) {
  await page.goto(path);
  await expect(
    page.getByRole("heading", { level: 1, name: heading }),
  ).toBeVisible();
}

test("Eero's housing allowance: How we know this, the graph from the letter to the finding", async ({
  page,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");
  test.setTimeout(120_000);
  const posted = writesTo(page);
  await signInAs(page, "eero.testi@example.com");

  await test.step("The link on the Benefits card", async () => {
    await open(page, "/benefits", "Your benefits");
    await main(page)
      .getByRole("link", { name: "How we know this: Housing allowance" })
      .click();
    await page.waitForURL(/\/benefits\/[^/]+\/lineage$/);
    await expect(
      page.getByRole("heading", { level: 1, name: "How we know this" }),
    ).toBeVisible();
  });

  await test.step("The graph's columns, from the sources to the decision checked", async () => {
    const graph = page.getByRole("region", {
      name: "Where the amount comes from, column by column",
    });
    await expect(graph).toBeVisible();
    for (const column of [
      "Sources",
      "Facts and decisions",
      "Law and rule values",
      "Calculation steps",
      "The amount",
      "The decision checked",
    ])
      await expect(
        graph.getByRole("heading", { level: 2, name: column }),
      ).toBeVisible();
    // The housing allowance is the decision's amount; our own calculation differs, and its finding
    // is the one open on Now.
    await expect(
      graph.getByText(
        "This is the decision's amount. Our calculation is shown for comparison only.",
      ),
    ).toBeVisible();
    await expect(graph.getByText("938/2014, section 16").first()).toBeVisible();
    await expect(
      graph.getByRole("button", { name: "Show the finding" }),
    ).toBeVisible();
  });

  await test.step("The finding opens in a sheet", async () => {
    await page.getByRole("button", { name: "Show the finding" }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toBeHidden();
  });

  await checkScreen(page, "lineage");
  expect(posted).toEqual([]);
});

test("Jari's toimeentulotuki: the law's section with what changed, and the calendar file", async ({
  page,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");
  test.setTimeout(120_000);
  const posted = writesTo(page);
  await signInAs(page, "anna.testi@example.com");

  await test.step("Benefits: the trace's law sections", async () => {
    await open(page, "/benefits", "Your benefits");
    const card = main(page)
      .getByRole("listitem")
      .filter({
        has: page.getByRole("heading", { level: 2, name: "Social assistance" }),
      });
    await card
      .getByRole("button", { name: /^Our calculation for / })
      .first()
      .click();
    await expect(
      card.getByRole("list", { name: "Calculation steps" }),
    ).toBeVisible();

    // Section 9, the basic amount: the sheet lists its wordings and compares with the previous.
    await card
      .getByRole("button", { name: "1412/1997, section 9" })
      .first()
      .click();
    const sheet = page.getByRole("dialog");
    await expect(sheet.getByRole("heading", { name: /§/ })).toBeVisible();
    const versions = sheet.getByRole("list", {
      name: "Versions of this section",
    });
    expect(await versions.getByRole("listitem").count()).toBeGreaterThan(1);
    await expect(
      sheet.getByText(
        "Added text is underlined. Removed text is struck through.",
      ),
    ).toBeVisible();
    expect(await sheet.locator("ins").count()).toBeGreaterThan(0);
    expect(await sheet.locator("del").count()).toBeGreaterThan(0);
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toBeHidden();

    // Section 7 a: a newer wording applies from 1 December 2026, a click away.
    await card
      .getByRole("button", { name: "1412/1997, section 7 a" })
      .first()
      .click();
    await expect(
      sheet.getByText(/^A newer wording applies from /),
    ).toBeVisible();
    await sheet.getByRole("button", { name: "See what changed" }).click();
    await expect(
      sheet.getByText(
        "Added text is underlined. Removed text is struck through.",
      ),
    ).toBeVisible();
    expect(await sheet.locator("ins, del").count()).toBeGreaterThan(0);
    await checkScreen(page, "section sheet with its diff");
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toBeHidden();
  });

  await test.step("Timeline: the calendar file holds the confirmed dates", async () => {
    await open(page, "/timeline", "Timeline");
    // What the file should hold, from the served view: tracked deadlines, active obligations and
    // the replies awaited (the Timeline's own rule, task 13.6).
    const timeline = await api(page, "/v1/timeline");
    expect(timeline.status).toBe(200);
    const due = (
      timeline.body.entries as {
        kind: string;
        status?: string;
        due: { value: string };
      }[]
    )
      .filter(
        (e) =>
          (e.kind === "deadline" && e.status === "tracked") ||
          e.kind === "obligation" ||
          (e.kind === "draft_reply" &&
            (e.status === "submitted" || e.status === "awaiting")),
      )
      .map((e) => e.due.value.replace(/-/g, ""))
      .sort();
    // His reconsideration request's deadline is tracked.
    expect(due.length).toBeGreaterThan(0);

    const download = page.waitForEvent("download");
    await main(page)
      .getByRole("button", { name: "Download calendar (.ics)" })
      .click();
    const file = await download;
    expect(file.suggestedFilename()).toBe("raindeer-calendar.ics");
    const text = await readFile(await file.path(), "utf8");
    expect(text.startsWith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n")).toBe(true);
    expect(text.endsWith("END:VCALENDAR\r\n")).toBe(true);
    const starts = [...text.matchAll(/^DTSTART;VALUE=DATE:(\d{8})\r$/gm)]
      .map((m) => m[1])
      .sort();
    expect(starts).toEqual(due);
    await checkScreen(page, "timeline");
  });

  expect(posted).toEqual([]);
});
