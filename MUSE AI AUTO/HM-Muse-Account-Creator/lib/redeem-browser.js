"use strict";

const { classifyRedeemPanel } = require("./redeem-outcome");

async function firstVisible(locator) {
  const count = await locator.count();
  for (let i = 0; i < count; i++) {
    const item = locator.nth(i);
    if (await item.isVisible().catch(() => false)) return item;
  }
  return null;
}

async function visibleText(page, text) {
  return Boolean(await firstVisible(page.getByText(text, { exact: true })));
}

async function openRedeemDialog({ page, context, openSettings, onLog, isStopped }) {
  const pages = () => context && typeof context.pages === "function" ? context.pages() : [page];
  for (const candidate of pages()) {
    if (await visibleText(candidate, "Redeem a code")) return candidate;
  }
  const opened = await openSettings({ page, context, onLog, isStopped });
  if (!opened.opened) throw new Error("Could not open Muse settings for redemption.");
  for (const candidate of pages()) {
    const entry = await firstVisible(candidate.getByText("Redeem invite code", { exact: true }));
    if (!entry) continue;
    await entry.click({ timeout: 5000 });
    await candidate.getByText("Redeem a code", { exact: true }).first().waitFor({ state: "visible", timeout: 10000 });
    return candidate;
  }
  throw new Error("Redeem invite code entry was not found.");
}

async function redeemOnOpenPage(page, code, { isStopped, timeoutMs = 15000, pollMs = 500 } = {}) {
  const clean = String(code || "").trim().toUpperCase();
  if (!/^[A-Z0-9]{6}$/.test(clean) || !(await visibleText(page, "Redeem a code"))) return "unknown";
  const dialogs = page.getByRole("dialog").filter({ hasText: /redeem a code/i });
  let scope;
  const count = await dialogs.count();
  if (count === 1) scope = dialogs.first();
  else if (count === 0) scope = (await firstVisible(page.getByText("Redeem a code", { exact: true }))).locator("xpath=ancestor::*[.//input and .//button][1]");
  else return "unknown";
  if ((await scope.count()) !== 1 || !(await scope.isVisible().catch(() => false))) return "unknown";
  const inputs = scope.locator("input:visible");
  if ((await inputs.count()) !== 6) return "unknown";
  for (let i = 0; i < 6; i++) {
    if (isStopped && isStopped()) return "unknown";
    await inputs.nth(i).fill(clean[i]);
  }
  let entered = "";
  for (let i = 0; i < 6; i++) entered += await inputs.nth(i).inputValue();
  if (entered.toUpperCase() !== clean) return "unknown";
  const confirm = scope.getByRole("button", { name: /^confirm$/i });
  if ((await confirm.count()) !== 1 || !(await confirm.isEnabled())) return "unknown";
  const before = await page.locator("body").innerText();
  // A previous result could remain visible after changing the input.
  if (/your\s+code\s+redemption\s+was\s+successful|this\s+referral\s+code\s+has\s+no\s+remaining\s+uses\s+left/i.test(before)) return "unknown";
  await confirm.click({ timeout: 5000 });
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (isStopped && isStopped()) return "unknown";
    const text = await page.locator("body").innerText().catch(() => "");
    let displayed = "";
    if ((await inputs.count().catch(() => 0)) === 6) {
      for (let i = 0; i < 6; i++) displayed += await inputs.nth(i).inputValue().catch(() => "");
    }
    const outcome = classifyRedeemPanel({ text, expectedCode: clean, submittedCode: clean,
      displayedCode: displayed, responseIsFresh: Boolean(text && text !== before) });
    if (outcome !== "unknown") return outcome;
    await new Promise((resolve) => setTimeout(resolve, pollMs));
  }
  return "unknown";
}

module.exports = { openRedeemDialog, redeemOnOpenPage };
