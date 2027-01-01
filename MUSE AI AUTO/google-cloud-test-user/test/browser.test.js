"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const { chromium } = require("playwright-core");
const { addTestUser } = require("../flow");

const project = "example-project-123";
const email = "tester@example.com";
const url = "https://console.cloud.google.com/auth/audience?project=" + project;

test("offline sample page: add, save, reload and verify a test user", { skip: process.env.RUN_BROWSER_TESTS !== "1" }, async () => {
  const users = [];
  const browser = await chromium.launch({ headless: true });
  try {
    const page = await browser.newPage();
    await page.route("**/*", async (route) => {
      const request = route.request();
      if (request.url() === "https://console.cloud.google.com/fake-save" && request.method() === "POST") {
        users.push(JSON.parse(request.postData()).email);
        return route.fulfill({ status: 200, contentType: "application/json", body: "{}" });
      }
      if (request.url() !== url) return route.abort();
      const rows = users.map((user) => "<tr><td>" + user + "</td></tr>").join("");
      const body = `<!doctype html><html><body>
        <p>Publishing status: Testing</p><h2>Test users</h2>
        <table>${rows}</table><button id="add">Add users</button>
        <script>
          document.querySelector('#add').onclick = () => {
            const overlay = document.createElement('div');
            overlay.className = 'cdk-overlay-pane';
            overlay.innerHTML = '<div role="dialog"><input id="email"><div id="chips"></div><button id="save">Save</button></div>';
            document.body.append(overlay);
            const input = overlay.querySelector('#email');
            input.addEventListener('keydown', e => { if (e.key === 'Enter') { const chip = document.createElement('span'); chip.textContent = input.value; overlay.querySelector('#chips').append(chip); input.value = ''; } });
            overlay.querySelector('#save').onclick = async () => { const email = overlay.querySelector('#chips').textContent; await fetch('/fake-save', {method:'POST', body:JSON.stringify({email})}); overlay.remove(); };
          };
        </script></body></html>`;
      return route.fulfill({ status: 200, contentType: "text/html", body });
    });
    await page.goto(url);
    const result = await addTestUser(page, project, email);
    assert.deepEqual(result, { status: "added" });
    assert.deepEqual(users, [email]);
    assert.deepEqual(await addTestUser(page, project, email), { status: "already_present" });
  } finally {
    await browser.close();
  }
});
