import { expect, test, type Page } from "@playwright/test";

const PASSWORD = process.env.E2E_PASSWORD || "";

async function login(page: Page, email: string, locale = "en") {
  await page.goto(`/${locale}/login`);
  await page.locator('input[type="email"]').fill(email);
  await page.locator('input[type="password"]').fill(PASSWORD);
  await page.locator('button[type="submit"]').click();
  await page.waitForURL((url) => !url.pathname.endsWith("/login"));
}

test.beforeAll(() => {
  if (!PASSWORD) throw new Error("Set E2E_PASSWORD to the SEED_USER_PASSWORD used for the seed.");
});

test("unauthenticated visitors are sent to login, and Arabic is right-to-left", async ({ page }) => {
  await page.goto("/en/student");
  await expect(page).toHaveURL(/\/en\/login/);
  await page.goto("/ar/login");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(page.getByRole("heading", { name: "تسجيل الدخول" })).toBeVisible();
});

test("wrong password shows a localized problem message", async ({ page }) => {
  await page.goto("/en/login");
  await page.locator('input[type="email"]').fill("stu_quiz_open@example.edu");
  await page.locator('input[type="password"]').fill("wrong-password");
  await page.locator('button[type="submit"]').click();
  await expect(page.getByText("The email or password is incorrect.")).toBeVisible();
});

test("student: dashboard, grades, register and drop a course", async ({ page }) => {
  await login(page, "stu_good_standing@example.edu");
  await expect(page).toHaveURL(/\/en\/student$/);
  await expect(page.getByText("Cumulative GPA")).toBeVisible();
  await page.getByRole("link", { name: "Grades" }).click();
  await expect(page.getByRole("heading", { name: "Grades and GPA" })).toBeVisible();
  await page.getByRole("link", { name: "Course enrollment" }).click();
  await expect(page.getByText("Registration open")).toBeVisible();
  await page.getByPlaceholder("Search by code or title").fill("CS203");
  const enroll = page.getByRole("button", { name: "Enroll" }).first();
  await enroll.click();
  await expect(page.getByRole("status")).toContainText("Enrolled in CS203");
  await page.getByRole("button", { name: "Drop" }).first().click();
  await expect(page.getByRole("status")).toContainText("Course dropped");
});

test("student without the prerequisite gets a clear error", async ({ page }) => {
  await login(page, "stu_missing_prereq@example.edu");
  await page.getByRole("link", { name: "Course enrollment" }).click();
  await page.getByPlaceholder("Search by code or title").fill("CS201");
  await page.getByRole("button", { name: /Enroll|Join waitlist/ }).first().click();
  await expect(page.getByText("You have not passed the prerequisites for this course.")).toBeVisible();
});

test("student cannot open the administration portal", async ({ page }) => {
  await login(page, "stu_good_standing@example.edu");
  await expect(page).toHaveURL(/\/en\/student$/);
  await page.goto("/en/admin/users");
  await expect(page.getByText("does not have access")).toBeVisible();
});

test("student: submit an academic request in Arabic", async ({ page }) => {
  await login(page, "stu_low_attendance@example.edu", "ar");
  await page.goto("/ar/student/requests");
  await page.locator("textarea").first().fill("أحتاج إلى مراجعة جدولي الدراسي");
  await page.getByRole("button", { name: "إرسال الطلب" }).click();
  await expect(page.getByText("تم إرسال الطلب.")).toBeVisible();
});

test("instructor: section workspace with roster, attendance and gradebook", async ({ page }) => {
  await login(page, "ins_two_sections@example.edu");
  await expect(page).toHaveURL(/\/en\/instructor$/);
  await page.getByRole("link", { name: "Open section" }).first().click();
  await expect(page.getByRole("tab", { name: "Roster" })).toBeVisible();
  await page.getByRole("tab", { name: "Attendance" }).click();
  await page.getByRole("button", { name: /Save attendance|Update attendance/ }).click();
  await expect(page.getByText("Attendance saved.")).toBeVisible();
  await page.getByRole("tab", { name: "Gradebook" }).click();
  await expect(page.getByRole("heading", { name: "Gradebook" })).toBeVisible();
});

test("registrar: approvals, grade publication, risk alerts and student record", async ({ page }) => {
  await login(page, "reg_main@example.edu");
  await expect(page).toHaveURL(/\/en\/admin$/);
  await page.getByRole("link", { name: "Approvals" }).click();
  await expect(page.getByRole("heading", { name: "Approvals" })).toBeVisible();
  await page.getByRole("link", { name: "Grade publication" }).click();
  await expect(page.getByRole("heading", { name: "Grade publication" })).toBeVisible();
  await page.getByRole("link", { name: "Insights (preview)" }).click();
  await expect(page.getByText("synthetic placeholder model")).toBeVisible();
  await page.getByRole("link", { name: "Students" }).click();
  await page.getByPlaceholder("Name, number or email").fill("SYN");
  await page.locator("table a").first().click();
  await expect(page.getByText("Transcript")).toBeVisible();
});

test("admin: users, catalog and audit log", async ({ page }) => {
  await login(page, "adm_general@example.edu");
  await page.getByRole("link", { name: "Users" }).click();
  await expect(page.getByRole("button", { name: "New account" })).toBeVisible();
  await page.getByRole("link", { name: "Catalog & sections" }).click();
  await expect(page.getByRole("tab", { name: "Courses" })).toBeVisible();
  await page.getByRole("link", { name: "Audit log" }).click();
  await expect(page.getByText("auth.login").first()).toBeVisible();
});

test("student: take an open quiz", async ({ page }) => {
  await login(page, "stu_quiz_open@example.edu");
  await page.getByRole("link", { name: "Assignments & quizzes" }).click();
  await expect(page.getByRole("columnheader", { name: "Score" })).toBeVisible();
  const row = page.locator("tr", { hasText: "Quiz" }).filter({ hasText: "Open" }).first();
  // The seed leaves one quiz open for this account; a previous run may already have submitted it.
  const open = await row.waitFor({ timeout: 5_000 }).then(() => true, () => false);
  test.skip(!open, "no open quiz left (already submitted on this database)");
  await row.locator("a").click();
  await page.getByRole("button", { name: /Start attempt|Resume attempt/ }).click();
  await expect(page.locator("fieldset").first()).toBeVisible();
  for (const group of await page.locator("fieldset").all()) {
    const choice = group.locator('input[type="radio"], input[type="checkbox"]').first();
    if (await choice.count()) await choice.check();
    else await group.locator("input").first().fill("1");
  }
  await page.getByRole("button", { name: "Submit" }).click();
  await expect(page.getByText("Submitted.")).toBeVisible();
});
