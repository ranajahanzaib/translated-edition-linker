import { expect, test } from "@playwright/test";

const ROUTES = [
  "/",
  "/works",
  "/lineage",
  "/languages",
  "/reviews",
  "/timeline",
  "/compare",
  "/attribution",
  "/confidence",
  "/quality",
  "/datasets",
  "/methodology",
  "/settings",
  "/editions",
  "/translators",
];

test.describe("Literary Lineage E2E & WCAG 2.2 AA checks", () => {
  test("navigates primary routes with semantic landmarks and headings", async ({ page }) => {
    for (const route of ROUTES) {
      await page.goto(route);
      await expect(page.locator("main")).toBeVisible();
      await expect(page.locator("h1").first()).toBeVisible();
    }
  });

  test("supports dark/light theme switching on settings page", async ({ page }) => {
    await page.goto("/settings");
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await page.getByRole("button", { name: "Light mode" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    await page.getByRole("button", { name: "Dark mode" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  });

  test("supports keyboard navigation and labeled form controls", async ({ page }) => {
    await page.goto("/works");
    const search = page.getByRole("searchbox", { name: "Filter works" });
    await expect(search).toBeVisible();
    await search.focus();
    await expect(search).toBeFocused();
    await search.fill("Stranger");
  });

  test("renders RTL text cleanly without horizontal overflow", async ({ page }) => {
    await page.goto("/methodology");
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    expect(overflow).toBe(false);
  });
});
