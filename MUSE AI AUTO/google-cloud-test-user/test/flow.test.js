"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const { ROWS, DIALOG_INPUTS, DIALOGS, DIALOG_BUTTONS, validProject, validEmail, correctPage, addTestUser } = require("../flow");

const PROJECT = "example-project-123";
const EMAIL = "tester@example.com";

function fakePage({ present = false, persist = true, testing = true, inputCount = 1, saveThrows = false } = {}) {
  const state = { present, persist, dialog: false, filled: "", chip: false, saved: 0, reloads: 0, clicked: 0 };
  const input = {
    first() { return this; },
    async waitFor({ state: expected }) { if ((expected === "visible") !== state.dialog) throw new Error("Unexpected dialog state"); },
    async count() { return inputCount; },
    async isEditable() { return true; },
    async fill(value) { state.filled = value; },
    async press() { state.chip = true; },
  };
  const page = {
    url() { return "https://console.cloud.google.com/auth/audience?project=" + PROJECT; },
    getByRole() {
      return { async count() { return 1; }, async isEnabled() { return true; }, async click() { state.clicked++; state.dialog = true; } };
    },
    locator(selector) {
      if (selector === "body") return { async innerText() { return testing ? "Testing\nTest users" : "Production"; } };
      if (selector === ROWS) return { filter() { return { async count() { return state.present ? 1 : 0; }, nth() { return { getByText() { return { async isVisible() { return state.present; } }; } }; } }; } };
      if (selector === DIALOG_INPUTS) return input;
      if (selector === DIALOGS) return { getByText() { return { first() { return { async isVisible() { return state.chip; } }; } }; } };
      if (selector === DIALOG_BUTTONS) return { filter() { return { async count() { return 1; }, async isEnabled() { return true; }, async click() { state.saved++; if (saveThrows) throw new Error("unknown save result"); state.dialog = false; if (persist) state.present = true; } }; } };
      throw new Error("Unexpected selector: " + selector);
    },
    async reload() { state.reloads++; },
    async waitForTimeout() {},
  };
  return { page, state };
}

test("validates input and exact Google Cloud project URL", () => {
  assert.equal(validProject(PROJECT), true);
  assert.equal(validProject("Not A Project"), false);
  assert.equal(validEmail(EMAIL), true);
  assert.equal(validEmail("invalid email"), false);
  assert.equal(correctPage("https://console.cloud.google.com/auth/audience?project=" + PROJECT, PROJECT), true);
  assert.equal(correctPage("https://console.cloud.google.com.evil.example/auth/audience?project=" + PROJECT, PROJECT), false);
  assert.equal(correctPage("https://console.cloud.google.com/auth/audience?project=other-project", PROJECT), false);
});

test("adds one user and only reports success after reload and row check", async () => {
  const { page, state } = fakePage();
  assert.deepEqual(await addTestUser(page, PROJECT, EMAIL), { status: "added" });
  assert.equal(state.filled, EMAIL);
  assert.equal(state.saved, 1);
  assert.equal(state.reloads, 1);
});

test("an existing user is not added twice", async () => {
  const { page, state } = fakePage({ present: true });
  assert.deepEqual(await addTestUser(page, PROJECT, EMAIL), { status: "already_present" });
  assert.equal(state.clicked, 0);
});

test("stops before saving when the page or dialog is ambiguous", async () => {
  const production = fakePage({ testing: false });
  assert.deepEqual(await addTestUser(production.page, PROJECT, EMAIL), { status: "not_testing" });
  assert.equal(production.state.saved, 0);
  const ambiguous = fakePage({ inputCount: 2 });
  assert.deepEqual(await addTestUser(ambiguous.page, PROJECT, EMAIL), { status: "dialog_unclear" });
  assert.equal(ambiguous.state.saved, 0);
});

test("a save that cannot be verified is never reported successful", async () => {
  const missing = fakePage({ persist: false });
  assert.deepEqual(await addTestUser(missing.page, PROJECT, EMAIL), { status: "unconfirmed" });
  const error = fakePage({ saveThrows: true });
  assert.deepEqual(await addTestUser(error.page, PROJECT, EMAIL), { status: "unconfirmed" });
});
