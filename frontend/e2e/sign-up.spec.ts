import { expect, test } from "@playwright/test";

// Self-registration (ADR-0030): a new, made-up account per run. The accounts stay in the local
// realm until it is recreated (docs/owner-checklist.md, task 10.10).
test("signs up from the landing page: create an account, then the deal screen and onboarding", async ({
  page,
}) => {
  const email = `signup-${crypto.randomUUID()}@example.com`;
  // A throwaway password for a throwaway account on the local stack.
  const secret = `Test-${crypto.randomUUID()}`;

  await page.goto("/");
  await page.getByRole("link", { name: "Create an account" }).first().click();
  await expect(page).toHaveURL(/localhost:8080\/realms\/raindeer\//);
  await expect(
    page.getByRole("heading", { level: 1, name: "Create an account" }),
  ).toBeVisible();
  await expect(
    page.getByText(/This is a demonstration environment/),
  ).toBeVisible();

  // The email address is the username: there is no username field.
  // By accessible name: the labels' text also holds the required mark ("Email *"), which is
  // hidden from assistive technology and so from the name.
  const field = (name: string) =>
    page.getByRole("textbox", { name, exact: true });
  await expect(field("Username")).toHaveCount(0);
  await field("Email").fill(email);
  await field("Password").fill(secret);
  await field("Confirm password").fill(secret);
  await field("First name").fill("Testi");
  await field("Last name").fill("Käyttäjä");
  await page.getByRole("button", { name: "Create account" }).click();

  // The callback registers the user with the API (ADR-0010); a new user meets the deal first.
  await page.waitForURL(/\/welcome$/);
  await expect(
    page.getByRole("heading", { level: 1, name: "Welcome to rAIndeer" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Continue" }).click();
  await page.waitForURL(/\/onboarding$/);
});
