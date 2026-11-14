import { expect, test } from "@playwright/test";

import { checkScreen, confirmSignOut, password, signInTo } from "./support";

// `RAINDEER_SCREENSHOTS=1 just e2e settings` also saves the task's screenshots (task 10.12a).
test("Settings on its cards; the theme chosen there holds across a reload and a sign-out", async ({
  page,
}) => {
  test.skip(!password, "KEYCLOAK_TEST_USER_PASSWORD is not set");

  await signInTo(page, "/settings");
  await expect(
    page.getByRole("heading", { level: 1, name: "Settings" }),
  ).toBeVisible();
  for (const name of ["Appearance", "Language and reading", "Your account"])
    await expect(page.getByRole("region", { name })).toBeVisible();
  await checkScreen(page, "settings", "10.12a-settings");

  const html = page.locator("html");
  const dark = page
    .getByRole("region", { name: "Appearance" })
    .getByRole("radio", { name: "Dark" });
  await dark.click();
  await expect(html).toHaveAttribute("data-theme", "dark");

  // The server renders it from the cookie: no flash of the other theme.
  await page.reload();
  await expect(html).toHaveAttribute("data-theme", "dark");
  await expect(dark).toHaveAttribute("aria-checked", "true");

  // Sign-out ends the session, not the theme: the landing page is dark too.
  await page.getByRole("button", { name: "Account" }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await confirmSignOut(page);
  await expect(page).toHaveURL("http://localhost:3100/");
  await expect(html).toHaveAttribute("data-theme", "dark");
});
