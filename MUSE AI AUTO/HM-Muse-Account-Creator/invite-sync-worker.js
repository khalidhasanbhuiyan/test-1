"use strict";

const os = require("os");
const path = require("path");
const readline = require("readline");
const { chromium } = require("playwright");
const { parseInvitePanel } = require("./lib/invite-panel");

const send = (value) => process.stdout.write(JSON.stringify(value) + "\n");
const input = readline.createInterface({ input: process.stdin });
let context;
let page;
let busy = false;
let closing = false;

async function close() {
  if (closing) return;
  closing = true;
  if (context) await context.close().catch(() => {});
  input.close();
}

input.on("line", async (line) => {
  let data;
  try { data = JSON.parse(line); } catch { send({ type: "error" }); return; }
  if (data.action === "close") { await close(); return; }
  if (busy) { send({ type: "error" }); return; }
  busy = true;
  try {
    if (data.action === "open") {
      if (context) throw new Error("Already open.");
      const dir = path.join(process.env.LOCALAPPDATA || os.homedir(), "FakeMailLocalTest", "owner-browser");
      context = await chromium.launchPersistentContext(dir, { headless: false, viewport: null });
      page = context.pages()[0] || await context.newPage();
      await page.goto("https://muse.ai/", { waitUntil: "domcontentloaded", timeout: 60000 });
      send({ type: "opened" });
    } else if (data.action === "read") {
      if (!page || new URL(page.url()).hostname !== "muse.ai") throw new Error("Open Muse first.");
      const parsed = parseInvitePanel(await page.locator("body").innerText({ timeout: 10000 }));
      send(parsed ? { type: "panel", ...parsed } : { type: "not_found" });
    } else {
      send({ type: "error" });
    }
  } catch {
    send({ type: "error" });
  } finally {
    busy = false;
  }
});
input.on("close", () => { if (!closing) void close(); });
