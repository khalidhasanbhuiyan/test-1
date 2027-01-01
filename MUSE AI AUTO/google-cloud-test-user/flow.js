"use strict";

const ROWS = "tr, [role=row], li";
const DIALOG_INPUTS = ".cdk-overlay-pane input:visible, [role=dialog] input:visible, mat-dialog-container input:visible, .cdk-overlay-pane textarea:visible, [role=dialog] textarea:visible";
const DIALOGS = ".cdk-overlay-pane:visible, [role=dialog]:visible, mat-dialog-container:visible";
const DIALOG_BUTTONS = ".cdk-overlay-pane button:visible, [role=dialog] button:visible, mat-dialog-container button:visible";

function validProject(project) {
  return /^[a-z][a-z0-9-]{4,28}[a-z0-9]$/.test(project);
}

function validEmail(email) {
  return /^[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}$/i.test(email) && email.length <= 254;
}

function correctPage(url, project) {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" && parsed.hostname === "console.cloud.google.com" &&
      /^\/auth\/audience\/?$/.test(parsed.pathname) && parsed.searchParams.get("project") === project;
  } catch {
    return false;
  }
}

async function emailInRows(page, email) {
  const rows = page.locator(ROWS).filter({ hasText: email });
  const count = await rows.count();
  for (let i = 0; i < count; i++) {
    if (await rows.nth(i).getByText(email, { exact: true }).isVisible().catch(() => false)) return true;
  }
  return false;
}

async function addTestUser(page, project, email, log = () => {}) {
  if (!validProject(project) || !validEmail(email)) return { status: "invalid" };
  if (!correctPage(page.url(), project)) return { status: "wrong_page" };
  const body = await page.locator("body").innerText({ timeout: 10000 });
  if (!/\btest users\b/i.test(body) || !/\btesting\b/i.test(body)) return { status: "not_testing" };
  if (await emailInRows(page, email)) return { status: "already_present" };

  const addButton = page.getByRole("button", { name: /^\+?\s*add users?\s*$/i });
  if ((await addButton.count()) !== 1 || !(await addButton.isEnabled())) return { status: "add_button_missing" };
  if (!correctPage(page.url(), project)) return { status: "wrong_page" };
  await addButton.click();
  const input = page.locator(DIALOG_INPUTS);
  await input.first().waitFor({ state: "visible", timeout: 12000 });
  if ((await input.count()) !== 1 || !(await input.isEditable())) return { status: "dialog_unclear" };
  await input.fill(email);
  await input.press("Enter");
  const emailChip = page.locator(DIALOGS).getByText(email, { exact: true }).first();
  if (!(await emailChip.isVisible().catch(() => false))) return { status: "email_not_confirmed" };
  const save = page.locator(DIALOG_BUTTONS).filter({ hasText: /^\s*save\s*$/i });
  if ((await save.count()) !== 1 || !(await save.isEnabled())) return { status: "save_unavailable" };
  if (!correctPage(page.url(), project)) return { status: "wrong_page" };
  log("Saving. Please do not switch project or close the browser.");
  try {
    await save.click();
    await input.waitFor({ state: "hidden", timeout: 15000 });
    if (!correctPage(page.url(), project)) return { status: "unconfirmed" };
    await page.reload({ waitUntil: "domcontentloaded", timeout: 30000 });
    for (let i = 0; i < 10; i++) {
      if (!correctPage(page.url(), project)) return { status: "unconfirmed" };
      if (await emailInRows(page, email)) return { status: "added" };
      await page.waitForTimeout(1500);
    }
  } catch {
    return { status: "unconfirmed" };
  }
  return { status: "unconfirmed" };
}

module.exports = { ROWS, DIALOG_INPUTS, DIALOGS, DIALOG_BUTTONS, validProject, validEmail, correctPage, addTestUser };
