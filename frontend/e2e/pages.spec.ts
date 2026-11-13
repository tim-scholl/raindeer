import { expect, test } from "@playwright/test";

import { checkScreen } from "./support";

// The two pages outside the sign-in (task 10.12a). The offline page as the service worker serves
// it is pwa.spec.ts's, on a production build; here it is visited directly.
// `RAINDEER_SCREENSHOTS=1 just e2e pages` also saves their screenshots.
test("the sign-in error and the offline page", async ({ page }) => {
  await page.goto("/auth/error");
  await expect(
    page.getByRole("heading", { level: 1, name: "Sign-in failed" }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Sign in again" }),
  ).toHaveAttribute("href", "/auth/login");
  await checkScreen(page, "sign-in error", "10.12a-sign-in-error");

  await page.goto("/offline");
  await expect(
    page.getByRole("heading", { level: 1, name: "You're offline" }),
  ).toBeVisible();
  await checkScreen(page, "offline", "10.12a-offline");
});
