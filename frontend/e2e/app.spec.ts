import { expect, test } from "@playwright/test";

async function signIn(page: import("@playwright/test").Page, email = "analyst@terragrid.dev") {
  await page.goto("/");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("Password123!");
  await page.getByRole("button", { name: "Sign in" }).last().click();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
}

test("explorer shows ranked cities and region details", async ({ page }) => {
  await signIn(page);
  await expect(page.getByText(/Ranking · Co2 Emissions/)).toBeVisible();
  await page.getByRole("button", { name: /Bengaluru/ }).first().click();
  await expect(page.getByRole("heading", { name: "Bengaluru" })).toBeVisible();
  await expect(page.locator("dt", { hasText: "Renewable Share" })).toBeVisible();
});

test("dashboard compares regions and assistant cites data", async ({ page }) => {
  await signIn(page);
  await page.getByRole("link", { name: "Dashboard" }).click();
  await expect(page.getByText("Side-by-side comparison")).toBeVisible();
  await page.getByRole("link", { name: "AI Assistant" }).click();
  await page.getByRole("button", { name: /Which cities have the highest CO2/ }).click();
  await expect(page.locator("table tbody tr").first()).toBeVisible();
});

test("viewer cannot import data", async ({ page }) => {
  await signIn(page, "viewer@terragrid.dev");
  await page.getByRole("link", { name: "Data" }).click();
  await expect(page.getByText(/Ask an admin for the analyst role/)).toBeVisible();
});
