import { expect, test, type Page } from "@playwright/test";

// Welcome intro and the decorative 3D layer. Neither may block sign-in or change a workflow.
const PASSWORD = process.env.E2E_PASSWORD || "";

async function signIn(page: Page, email: string) {
  await page.locator('input[type="email"]').fill(email);
  await page.locator('input[type="password"]').fill(PASSWORD);
  await page.locator('button[type="submit"]').click();
  await page.waitForURL((url) => !url.pathname.endsWith("/login"));
}

test.beforeAll(() => {
  if (!PASSWORD) throw new Error("Set E2E_PASSWORD to the SEED_USER_PASSWORD used for the seed.");
});

test("the intro plays once, can be skipped and replayed", async ({ page }) => {
  await page.goto("/en/login");
  const intro = page.getByRole("dialog", { name: "Welcome" });
  await expect(intro).toBeVisible();
  await expect(intro.getByText("Teaching and learning, in one place.")).toBeVisible();
  await intro.getByRole("button", { name: "Skip intro" }).click();
  await expect(intro).toHaveCount(0);

  // Seen once: a reload goes straight to the form.
  await page.reload();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await expect(page.locator(".intro")).toBeHidden();

  // On demand, and Escape closes it.
  await page.getByRole("button", { name: "Replay intro" }).click();
  await expect(intro).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(intro).toHaveCount(0);
  await expect(page.locator('input[type="email"]')).toBeEditable();
});

test("the intro ends by itself and signing in still works", async ({ page }) => {
  await page.goto("/en/login");
  await expect(page.locator(".intro")).toHaveCount(0, { timeout: 8000 });
  await signIn(page, "stu_good_standing@example.edu");
  await expect(page.getByRole("heading", { name: /Welcome/ })).toBeVisible();
});

test("the Arabic intro is right-to-left and translated", async ({ page }) => {
  await page.goto("/ar/login");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await page.getByRole("button", { name: "تخطي المقدمة" }).click();
  await expect(page.locator(".intro")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "إعادة عرض المقدمة" })).toBeVisible();
});

test.describe("reduced motion", () => {
  test.use({ reducedMotion: "reduce" });

  test("skips the intro and keeps the static artwork", async ({ page }) => {
    await page.goto("/en/login");
    await expect(page.locator(".intro")).toBeHidden();
    await signIn(page, "stu_good_standing@example.edu");
    const banner = page.locator(".dashboard-heading");
    await expect(banner.locator(".dashboard-art")).toBeVisible();
    await page.waitForTimeout(2500);
    await expect(banner.locator("canvas")).toHaveCount(0);
  });
});
