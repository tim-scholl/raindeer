import { expect, test, type Page } from "@playwright/test";

import { expectNoSeriousViolations, password, signInTo } from "./support";

/** Every URL in the page's Cache Storage. */
const cachedUrls = (page: Page) =>
  page.evaluate(async () => {
    const urls: string[] = [];
    for (const name of await caches.keys())
      for (const request of await (await caches.open(name)).keys())
        urls.push(new URL(request.url).pathname);
    return urls;
  });

test("the app installs, caches its shell only and shows the offline page", async ({
  page,
  context,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");

  await signInTo(page, "/now");
  await page.evaluate(() => navigator.serviceWorker.ready);
  await page.reload();
  expect(await page.evaluate(() => !!navigator.serviceWorker.controller)).toBe(
    true,
  );

  // Chrome's own installability check, as DevTools' Application panel runs it.
  const cdp = await page.context().newCDPSession(page);
  const { installabilityErrors } = await cdp.send(
    "Page.getInstallabilityErrors",
  );
  expect(installabilityErrors).toEqual([]);

  // Pages that read the case file through `/api/v1/*`, under the service worker.
  for (const path of ["/now", "/benefits", "/what-if", "/your-file"]) {
    const api = page.waitForResponse((r) => r.url().includes("/api/v1/"));
    await page.goto(path);
    await api;
    await page.waitForLoadState("networkidle");
    if (path === "/benefits" || path === "/what-if")
      await expectNoSeriousViolations(page);
  }
  const urls = await cachedUrls(page);
  expect(urls).toContain("/offline");
  expect(
    urls.filter(
      (url) =>
        !url.startsWith("/_next/static/") &&
        !url.startsWith("/icons/") &&
        url !== "/offline",
    ),
  ).toEqual([]);

  // Under the service worker, `/` is never a stale copy across a sign-out and a sign-in: the
  // landing page signed out, Now signed in (ADR-0030).
  await page.goto("/");
  await expect(page).toHaveURL(/\/now$/);
  await page.getByRole("button", { name: "Account" }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByRole("button", { name: /log ?out/i }).click();
  await expect(page).toHaveURL("http://localhost:3100/");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  // The test clears every cookie (Keycloak's session's too), so the landing page reads in
  // English again and Keycloak asks for the password.
  await context.clearCookies();
  await signInTo(page, "/now");
  await page.goto("/");
  await expect(page).toHaveURL(/\/now$/);

  await page.context().setOffline(true);
  await page.goto("/timeline");
  await expect(
    page.getByRole("heading", { name: "You're offline" }),
  ).toBeVisible();
  await expectNoSeriousViolations(page);
});
