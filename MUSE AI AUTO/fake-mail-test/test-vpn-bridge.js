"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const os = require("node:os");
const readline = require("node:readline");
const { spawn } = require("node:child_process");
const { createSession } = require("./vpn-bridge");

test("connects one VPN and disconnects cleanly", async () => {
  const states = [];
  let connected = false;
  const vpn = {
    async connect() { connected = true; },
    async disconnect() { connected = false; },
    isConnected() { return connected; },
  };
  const session = createSession(vpn, (state) => states.push(state));
  await session.start({ file: "test.ovpn" });
  assert.deepEqual(states, ["connecting", "connected"]);
  await session.stop();
  assert.equal(connected, false);
  assert.deepEqual(states, ["connecting", "connected", "stopped"]);
});

test("stopping during connection does not report a false connection", async () => {
  const states = [];
  let finish;
  const vpn = {
    connect() { return new Promise((resolve) => { finish = resolve; }); },
    async disconnect() { if (finish) finish(); },
    isConnected() { return true; },
  };
  const session = createSession(vpn, (state) => states.push(state));
  session.start({ file: "test.ovpn" });
  await session.stop();
  assert.deepEqual(states, ["connecting", "stopped"]);
});

test("a failed connection does not reveal raw error details", async () => {
  const states = [];
  const vpn = {
    async connect() { throw new Error("private detail"); },
    async disconnect() {},
  };
  const session = createSession(vpn, (state) => states.push(state));
  await session.start({ file: "test.ovpn" });
  await session.stop();
  assert.deepEqual(states, ["connecting", "failed", "stopped"]);
});

test("worker rejects an invalid config and exits without starting OpenVPN", async () => {
  const proc = spawn(process.execPath, [path.join(__dirname, "vpn-bridge.js")], { stdio: ["pipe", "pipe", "pipe"] });
  let output = "";
  proc.stdout.setEncoding("utf8");
  proc.stdout.on("data", (chunk) => { output += chunk; });
  const exited = new Promise((resolve, reject) => {
    proc.on("error", reject);
    proc.on("close", resolve);
  });
  proc.stdin.end(JSON.stringify({ action: "start", user: "user", pass: "private", bin: "openvpn", file: "missing.ovpn" }) + "\n");
  await exited;
  assert.match(output, /"status":"failed"/);
  assert.doesNotMatch(output, /private/);
});

test("worker starts and stops a simulated OpenVPN process over stdin", { skip: process.platform === "win32", timeout: 10000 }, async (t) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "vpn-bridge-test-"));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const binary = path.join(dir, "fake-openvpn");
  const config = path.join(dir, "test.ovpn");
  fs.writeFileSync(binary, '#!/usr/bin/env node\nprocess.stdout.write("Initialization Sequence Completed\\n"); setInterval(() => {}, 1000);\n', { mode: 0o700 });
  fs.writeFileSync(config, "# simulated config\n");
  const proc = spawn(process.execPath, [path.join(__dirname, "vpn-bridge.js")], { stdio: ["pipe", "pipe", "pipe"] });
  t.after(() => { if (proc.exitCode === null) proc.kill(); });
  const statuses = [];
  const reader = readline.createInterface({ input: proc.stdout });
  reader.on("line", (line) => {
    const { status } = JSON.parse(line);
    statuses.push(status);
    if (status === "connected") proc.stdin.write('{"action":"stop"}\n');
  });
  const exited = new Promise((resolve, reject) => { proc.on("error", reject); proc.on("close", resolve); });
  proc.stdin.write(JSON.stringify({ action: "start", user: "user", pass: "private", bin: binary, file: config }) + "\n");
  assert.equal(await exited, 0);
  assert.deepEqual(statuses, ["connecting", "connected", "stopped"]);
});
