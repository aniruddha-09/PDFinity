import fs from "node:fs";
import path from "node:path";
import { test, expect } from "@playwright/test";

const samplePdf = path.join(__dirname, "..", "fixtures", "sample.pdf");

test("signed-in user rotates a PDF and downloads the result", async ({ page }) => {
  const email = `rotate.${Date.now()}.${Math.floor(Math.random() * 1e6)}@example.com`;

  await page.goto("/auth/register");
  await page.getByLabel("Full Name (Optional)").fill("Rotate Tester");
  await page.getByLabel("Email Address").fill(email);
  await page.getByLabel("Password").fill("s3cret-pass");
  await page.getByRole("button", { name: "Create Account" }).click();
  await expect(page.getByRole("heading", { name: "Task Dashboard" })).toBeVisible();

  await page.goto("/tools/rotate");
  await expect(page.getByRole("heading", { name: "Rotate PDF Pages" })).toBeVisible();
  await page.getByLabel("Upload file").setInputFiles(samplePdf);
  await expect(page.getByText("sample.pdf")).toBeVisible();

  await page.getByRole("button", { name: "Rotate Document" }).click();
  await expect(page.getByRole("heading", { name: "Task Completed" })).toBeVisible({
    timeout: 45_000,
  });

  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download Processed File" }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe("rotated.pdf");

  const saved = await download.path();
  expect(saved).toBeTruthy();
  const bytes = fs.readFileSync(saved!);
  expect(bytes.subarray(0, 5).toString()).toBe("%PDF-");
  expect(bytes.length).toBeGreaterThan(500);

  await page.getByRole("navigation").getByRole("link", { name: "Dashboard", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Task Dashboard" })).toBeVisible();
  await expect(page.getByText(email)).toBeVisible();
  await expect(page.getByText("COMPLETED")).toBeVisible();
  await expect(page.getByText(/^rotate$/i)).toBeVisible();
  await expect(page.getByRole("link", { name: "Download" })).toBeVisible();
});
