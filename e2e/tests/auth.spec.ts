import { test, expect } from "@playwright/test";

function uniqueEmail() {
  return `ada.${Date.now()}.${Math.floor(Math.random() * 1e6)}@example.com`;
}

test("sign up, sign out, and sign back in", async ({ page }) => {
  const email = uniqueEmail();

  await page.goto("/auth/register");
  await page.getByLabel("Full Name (Optional)").fill("Ada Lovelace");
  await page.getByLabel("Email Address").fill(email);
  await page.getByLabel("Password").fill("s3cret-pass");
  await page.getByRole("button", { name: "Create Account" }).click();

  await expect(page.getByRole("heading", { name: "Task Dashboard" })).toBeVisible();
  await expect(page.getByText(email)).toBeVisible();
  await expect(page.getByRole("heading", { name: "No Processing Tasks Yet" })).toBeVisible();

  await page.getByRole("button", { name: "Sign Out" }).click();
  await expect(page.getByRole("navigation").getByRole("link", { name: "Sign In" })).toBeVisible();

  await page.goto("/auth/login");
  await page.getByLabel("Email Address").fill(email);
  await page.getByLabel("Password").fill("s3cret-pass");
  await page.getByRole("button", { name: "Sign In" }).click();

  await expect(page.getByRole("heading", { name: "Task Dashboard" })).toBeVisible();
  await expect(page.getByText(email)).toBeVisible();
});

test("rejects a wrong password", async ({ page }) => {
  await page.goto("/auth/login");
  await page.getByLabel("Email Address").fill("nobody@example.com");
  await page.getByLabel("Password").fill("s3cret-pass");
  await page.getByRole("button", { name: "Sign In" }).click();

  await expect(page.getByText("Invalid email or password.")).toBeVisible();
  await expect(page).toHaveURL(/\/auth\/login/);
});

test("browser blocks a too-short registration password", async ({ page }) => {
  await page.goto("/auth/register");
  await page.getByLabel("Email Address").fill(uniqueEmail());
  await page.getByLabel("Password").fill("short");
  await page.getByRole("button", { name: "Create Account" }).click();

  await expect(page).toHaveURL(/\/auth\/register/);
  const tooShort = await page.getByLabel("Password").evaluate((el: HTMLInputElement) => el.validity.tooShort);
  expect(tooShort).toBe(true);
});

test("dashboard sends an anonymous visitor to login", async ({ page }) => {
  await page.goto("/dashboard");
  await page.waitForURL("**/auth/login");
  await expect(page.getByRole("heading", { name: "User Authentication" })).toBeVisible();
});
