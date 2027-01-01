"use strict";

const os = require("os");
const path = require("path");
const readline = require("readline");
const { chromium } = require("playwright-core");
const { validProject, validEmail, addTestUser } = require("./flow");

const profile = path.join(process.env.LOCALAPPDATA || os.homedir(), "GoogleCloudTestUser", "browser-profile");
const output = (message) => process.stdout.write(JSON.stringify(message) + "\n");
let context;
let page;
let openingProject;
let working = false;

async function open(project) {
  if (!validProject(project)) throw new Error("Invalid project ID.");
  if (context) await context.close();
  context = await chromium.launchPersistentContext(profile, { channel: "chrome", headless: false, viewport: null });
  page = context.pages()[0] || await context.newPage();
  openingProject = project;
  await page.goto("https://console.cloud.google.com/auth/audience?project=" + encodeURIComponent(project), {
    waitUntil: "domcontentloaded", timeout: 60000,
  });
  output({ type: "opened" });
}

const lines = readline.createInterface({ input: process.stdin });
let closing = false;
async function close() {
  if (closing) return;
  closing = true;
  if (context) await context.close().catch(() => {});
  lines.close();
}
lines.on("line", async (line) => {
  let input;
  try { input = JSON.parse(line); } catch { output({ type: "error", message: "Invalid request." }); return; }
  if (input.action === "close") { await close(); return; }
  if (working) { output({ type: "error", message: "Wait for the current action to finish." }); return; }
  working = true;
  try {
    if (input.action === "open") {
      await open(input.project);
    } else if (input.action === "add") {
      if (!page || !context || input.project !== openingProject || !validEmail(input.email || "")) {
        output({ type: "result", status: "invalid" });
      } else {
        const result = await addTestUser(page, input.project, input.email, (message) => output({ type: "progress", message }));
        output({ type: "result", status: result.status });
      }
    } else {
      output({ type: "error", message: "Unknown action." });
    }
  } catch {
    output({ type: "error", message: "Could not complete the action. Check the browser and try again." });
  } finally {
    working = false;
  }
});
lines.on("close", () => { if (!closing) void close(); });
