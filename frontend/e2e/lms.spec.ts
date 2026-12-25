import { expect, test, type Page } from "@playwright/test";

// LMS flows (ADR-025) against a freshly seeded stack. E2E_PASSWORD = SEED_USER_PASSWORD.
const PASSWORD = process.env.E2E_PASSWORD || "";

async function login(page: Page, email: string, password = PASSWORD) {
  await page.goto("/en/login");
  await page.locator('input[type="email"]').fill(email);
  await page.locator('input[type="password"]').fill(password);
  await page.locator('button[type="submit"]').click();
  await page.waitForURL((url) => !url.pathname.endsWith("/login"));
}

test.beforeAll(() => {
  if (!PASSWORD) throw new Error("Set E2E_PASSWORD to the SEED_USER_PASSWORD used for the seed.");
});

test("student: course content, progress and discussions", async ({ page }) => {
  await login(page, "stu_good_standing@example.edu");
  await expect(page.getByRole("progressbar").first()).toBeVisible();
  await page.getByRole("link", { name: "My courses" }).first().click();
  await page.getByRole("link", { name: "Open course" }).first().click();
  await expect(page.getByRole("tab", { name: "Content" })).toBeVisible();
  await expect(page.getByText("Week 1: Introduction")).toBeVisible();

  const toggle = page.getByRole("button", { name: /Mark as (not )?complete/ }).first();
  const before = await toggle.textContent();
  await toggle.click();
  await expect(page.getByRole("button", { name: /Mark as (not )?complete/ }).first()).not.toHaveText(before ?? "");

  await page.getByRole("tab", { name: "Discussions" }).click();
  await expect(page.getByText("Questions about this week's reading")).toBeVisible();
  const title = `E2E topic ${Date.now()}`;
  await page.getByRole("button", { name: "New topic" }).click();
  await page.getByLabel("Title").fill(title);
  await page.getByLabel("Message").fill("Posted by the browser test.");
  await page.getByRole("button", { name: "Post", exact: true }).click();
  await expect(page.getByText(title)).toBeVisible();
});

test("student: practice quiz drawn from the question bank", async ({ page }) => {
  await login(page, "stu_good_standing@example.edu");
  await page.getByRole("link", { name: "Assignments & quizzes" }).first().click();
  await page.getByRole("link", { name: "Practice quiz (question bank)" }).first().click();
  const start = page.getByRole("button", { name: /Start attempt|Resume attempt/ });
  const available = await start.waitFor({ timeout: 10_000 }).then(() => true, () => false);
  test.skip(!available, "all attempts already used on this database");
  await start.click();
  const groups = page.locator("fieldset");
  await expect(groups.first()).toBeVisible();
  for (const group of await groups.all()) {
    const choice = group.locator('input[type="radio"], input[type="checkbox"]').first();
    if (await choice.count()) await choice.check();
    else await group.locator("input").first().fill("1");
  }
  await page.getByRole("button", { name: "Submit", exact: true }).click();
  await expect(page.getByText("Submitted.")).toBeVisible();
  await expect(page.getByText("Your attempts").first()).toBeVisible();
});

test("student: message an instructor", async ({ page }) => {
  await login(page, "stu_quiz_open@example.edu");
  await page.goto("/en/student/messages");
  await expect(page.getByText("Question about").first()).toBeVisible();
  await page.getByRole("button", { name: "New message" }).click();
  const recipient = page.getByLabel("Recipient");
  await expect(recipient.locator("option").nth(1)).toBeAttached();
  await recipient.selectOption({ index: 1 });
  await page.getByLabel("Subject").fill("E2E question");
  await page.getByLabel("Message", { exact: true }).fill("Hello from the browser test.");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText("Message sent.")).toBeVisible();
});

test("every portal has a calendar and a profile", async ({ page }) => {
  await login(page, "stu_good_standing@example.edu");
  await page.goto("/en/student/calendar");
  await expect(page.getByRole("heading", { name: "Calendar" })).toBeVisible();
  await page.goto("/en/student/profile");
  await expect(page.getByRole("heading", { name: "Security", exact: true })).toBeVisible();
  await expect(page.getByLabel("Current password")).toBeVisible();
});

test("change password from Profile > Security, then change it back", async ({ page }) => {
  const email = "stu_missing_prereq@example.edu";
  const temporary = "Temporary-Pass-2026!";
  await login(page, email);
  try {
    for (const [current, next] of [[PASSWORD, temporary], [temporary, PASSWORD]]) {
      await page.goto("/en/student/profile");
      await page.getByLabel("Current password").fill(current);
      await page.getByLabel("New password", { exact: false }).first().fill(next);
      await page.getByLabel("Confirm new password").fill(next);
      await page.getByRole("button", { name: "Change password" }).click();
      await expect(page.getByText("Password changed.")).toBeVisible();
    }
  } finally {
    // Never leave the demo account on the temporary password, even if a step failed.
    const api = page.request;
    const signedIn = await api.post("/api/v1/auth/login", { data: { email, password: temporary } });
    if (signedIn.ok()) {
      await api.post("/api/v1/me/password", { data: { current_password: temporary, new_password: PASSWORD } });
    }
  }
});

test("registrar issues a reset link and the account holder sets a password", async ({ page, browser }) => {
  await login(page, "reg_main@example.edu");
  await page.getByRole("link", { name: "Users" }).click();
  await page.getByRole("button", { name: "Reset password" }).first().click();
  const link = await page.getByLabel("Reset link").inputValue();
  expect(link).toContain("/reset-password#token=");

  const holder = await (await browser.newContext()).newPage();
  await holder.goto(link);
  await holder.getByLabel("New password", { exact: false }).first().fill("Holder-Pass-2026!");
  await holder.getByLabel("Confirm new password").fill("Holder-Pass-2026!");
  await holder.getByRole("button", { name: "Set password" }).click();
  await expect(holder.getByText("Your password has been changed.")).toBeVisible();
});

test("administrator sees LMS analytics", async ({ page }) => {
  await login(page, "adm_general@example.edu");
  await expect(page.getByText("Learning analytics")).toBeVisible();
  await expect(page.getByText("Most active courses")).toBeVisible();
});

test("instructor: build content, see analytics, open a question bank", async ({ page }) => {
  await login(page, "ins_two_sections@example.edu");
  await page.getByRole("link", { name: "Open section" }).first().click();
  await page.getByRole("tab", { name: "Content" }).click();
  await expect(page.getByText("Week 1: Introduction")).toBeVisible();
  const title = `E2E module ${Date.now()}`;
  await page.getByRole("button", { name: "New module" }).click();
  await page.getByLabel("Module title").fill(title);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText(title)).toBeVisible();

  await page.getByRole("tab", { name: "Analytics" }).click();
  await expect(page.getByRole("progressbar").first().or(page.getByText("%").first())).toBeVisible();

  await page.getByRole("tab", { name: "Discussions" }).click();
  await expect(page.getByText("Questions about this week's reading")).toBeVisible();

  await page.goto("/en/instructor/banks");
  await expect(page.getByRole("heading", { name: "Question banks" })).toBeVisible();
  await page.getByRole("link", { name: "Open" }).first().click();
  await expect(page.getByText("Which data structure follows first-in, first-out order?")).toBeVisible();
});

test("instructor uploads a file material and downloads it", async ({ page }) => {
  await login(page, "ins_two_sections@example.edu");
  await page.getByRole("link", { name: "Open section" }).first().click();
  await page.getByRole("tab", { name: "Announcements & materials" }).click();
  const title = `E2E handout ${Date.now()}`;
  await page.getByLabel("Title", { exact: false }).last().fill(title);
  await page.getByLabel("Kind").selectOption("file");
  await page.getByLabel("File to upload").setInputFiles({
    name: "handout.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.4\n% e2e handout\n%%EOF\n"),
  });
  await page.getByRole("button", { name: "Upload file" }).click();
  await expect(page.getByText("File uploaded.")).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: new RegExp(title) }).click();
  expect((await download).suggestedFilename()).toBe("handout.pdf");
});

test("student attaches files to an assignment and the instructor downloads them", async ({ page, browser, playwright, baseURL }) => {
  test.setTimeout(180_000);
  // Setup through the API. No demo student takes the demo instructor's courses, so one of the
  // instructor's students gets the demo password through the registrar's reset link.
  const signIn = async (email: string) => {
    const context = await playwright.request.newContext({ baseURL });
    expect((await context.post("/api/v1/auth/login", { data: { email, password: PASSWORD } })).ok()).toBeTruthy();
    return context;
  };
  const instructor = await signIn("ins_two_sections@example.edu");
  const registrar = await signIn("reg_main@example.edu");
  const anonymous = await playwright.request.newContext({ baseURL });
  try {
    const section: string = (await (await instructor.get("/api/v1/me/teaching")).json()).items[0].id;
    const roster: { status: string; student_user_id: string }[] = (await (await instructor.get(`/api/v1/sections/${section}/roster`)).json()).items;
    const studentId = roster.find((r) => r.status === "enrolled")!.student_user_id;
    const title = `E2E file assignment ${Date.now()}`;
    const created = await instructor.post(`/api/v1/sections/${section}/assessments`, {
      data: { type: "assignment", title, max_points: 10, due_at: new Date(Date.now() + 7 * 86_400_000).toISOString() },
    });
    expect(created.ok()).toBeTruthy();
    const assignment: string = (await created.json()).id;
    const reset = await registrar.post(`/api/v1/users/${studentId}/password-reset`);
    expect(reset.ok()).toBeTruthy();
    const { token, email } = await reset.json();
    expect((await anonymous.post("/api/v1/auth/password-reset", { data: { token, new_password: PASSWORD } })).ok()).toBeTruthy();

    // The student writes a short answer, attaches two files and submits.
    await login(page, email);
    await page.goto(`/en/student/assessments/${assignment}`);
    await page.getByLabel("Your answer").fill("My report is attached.");
    await page.getByLabel("Add files").setInputFiles([
      { name: "report.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n% e2e report\n%%EOF\n") },
      { name: "data.csv", mimeType: "text/csv", buffer: Buffer.from("x,y\n1,2\n") },
    ]);
    await expect(page.getByText("data.csv")).toBeVisible();
    await page.getByRole("button", { name: "Submit", exact: true }).click();
    await expect(page.getByText("Submitted.")).toBeVisible();
    const own = page.waitForEvent("download");
    await page.getByRole("link", { name: /report\.pdf/ }).click();
    expect((await own).suggestedFilename()).toBe("report.pdf");

    // The instructor sees the files with the submission and downloads one while grading.
    const teacher = await (await browser.newContext()).newPage();
    await login(teacher, "ins_two_sections@example.edu");
    await teacher.goto(`/en/instructor/sections/${section}`);
    await teacher.getByRole("tab", { name: "Assessments" }).click();
    await teacher.getByRole("row", { name: new RegExp(title) }).getByRole("button", { name: "Submissions" }).click();
    await expect(teacher.getByText("2 files")).toBeVisible();
    await teacher.getByRole("button", { name: "Grade", exact: true }).click();
    const graded = teacher.waitForEvent("download");
    await teacher.getByRole("dialog").getByRole("link", { name: /data\.csv/ }).click();
    expect((await graded).suggestedFilename()).toBe("data.csv");
  } finally {
    await Promise.all([instructor.dispose(), registrar.dispose(), anonymous.dispose()]);
  }
});
