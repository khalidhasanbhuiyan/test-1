"use strict";

const fs = require("fs");
const path = require("path");
const readline = require("readline");
const { VpnController } = require("./lib/vpn");
const { createAccount, openSettings } = require("./lib/creator");
const { openRedeemDialog, redeemOnOpenPage } = require("./lib/redeem-browser");

function sanitiseLog(value) {
  return String(value || "")
    .replace(/https?:\/\/\S+/gi, "[address]")
    .replace(/\b\d{6}\b/g, "[code]")
    .slice(0, 300);
}

function validStart(data, isFile = (file) => fs.statSync(file).isFile()) {
  const gmail = /^[^\s@]+@gmail\.com$/i;
  const target = /^[^\s@]+@(?:hi2\.in|telegmail\.com)$/i;
  if (!data || data.action !== "start" || !gmail.test(data.signupEmail || "") || !target.test(data.targetEmail || "") ||
      typeof data.user !== "string" || !data.user || typeof data.pass !== "string" || !data.pass ||
      typeof data.bin !== "string" || !data.bin || typeof data.config !== "string" ||
      path.extname(data.config).toLowerCase() !== ".ovpn") return false;
  if (data.fallbackConfigs !== undefined && (!Array.isArray(data.fallbackConfigs) || data.fallbackConfigs.length > 1000)) return false;
  const configs = [data.config, ...(data.fallbackConfigs || [])];
  try { return configs.every((file) => typeof file === "string" && path.extname(file).toLowerCase() === ".ovpn" && isFile(file)); } catch { return false; }
}

function createWorker({ send, makeVpn, create, openRedeem = openRedeemDialog, redeem = redeemOnOpenPage, vpnPollMs = 1000 }) {
  let vpn;
  let stopped = false;
  let vpnLost = false;
  let pendingOtp;
  let pendingRedeem;
  let pendingManual;
  let started = false;
  let promise;
  let id = 0;
  function cancelPending() {
    for (const item of [pendingOtp, pendingRedeem, pendingManual]) {
      if (item) item.reject(Object.assign(new Error("Stopped."), { code: "STOPPED" }));
    }
    pendingOtp = null;
    pendingRedeem = null;
    pendingManual = null;
  }
  const otpProvider = ({ inbox, address, after, purpose }) => new Promise((resolve, reject) => {
    if (stopped) return reject(Object.assign(new Error("Stopped."), { code: "STOPPED" }));
    const requestId = ++id;
    pendingOtp = { requestId, resolve, reject };
    send({ type: "otp", id: requestId, inbox, address, after: new Date(after).toISOString(), purpose });
  });
  const requestRedeem = (type, data = {}) => new Promise((resolve, reject) => {
    if (stopped) return reject(Object.assign(new Error("Stopped."), { code: "STOPPED" }));
    const requestId = ++id;
    pendingRedeem = { requestId, resolve, reject };
    send({ type, id: requestId, ...data });
  });
  return {
    start(data) {
      if (started) throw new Error("A test is already running.");
      started = true;
      promise = (async () => {
        let result;
        let vpnMonitor;
        let vpnExpected = false;
        let vpnTransition = false;
        try {
          vpn = makeVpn(data);
          const managedVpn = {
            connect: async (location) => {
              vpnTransition = true;
              vpnExpected = false;
              send({ type: "vpn_status", status: "connecting" });
              try {
                const connected = await vpn.connect(location);
                vpnExpected = true;
                send({ type: "vpn_status", status: "connected" });
                return connected;
              } catch (err) {
                send({ type: "vpn_status", status: "failed" });
                throw err;
              } finally {
                vpnTransition = false;
              }
            },
            disconnect: async () => {
              vpnTransition = true;
              vpnExpected = false;
              try {
                const disconnected = await vpn.disconnect();
                send({ type: "vpn_status", status: "disconnected" });
                return disconnected;
              } finally { vpnTransition = false; }
            },
          };
          const configs = [...new Set([data.config, ...(data.fallbackConfigs || [])])];
          const locations = configs.map((file, index) => ({ id: "proton-" + (index + 1), label: "VPN " + (index + 1), file }));
          if (typeof vpn.isConnected === "function") {
            vpnMonitor = setInterval(() => {
              if (!vpnExpected || vpnTransition || stopped) return;
              let connected = false;
              try { connected = vpn.isConnected(); } catch { /* fail closed */ }
              if (!connected) {
                vpnLost = true;
                stopped = true;
                send({ type: "vpn_status", status: "lost" });
                send({ type: "progress", message: "VPN process disconnected; stopping for review." });
                cancelPending();
              }
            }, vpnPollMs);
          }
          send({ type: "progress", message: "Starting signup with the app-managed VPN off. Disconnect any other VPN yourself." });
          const row = await create({
            gmail: data.signupEmail,
            domainMail: data.targetEmail,
            vpn: managedVpn,
            vpnLocations: locations,
            failedLocations: new Set(),
            otpProvider,
            onLog: (message) => send({ type: "progress", message: sanitiseLog(message) }),
            isStopped: () => stopped,
            headed: true,
            startWithVpn: false,
            stopOnRestriction: true,
            allowWaitlistVpn: true,
            stopOnProfile: true,
            requireNewAccount: true,
            requireVerifiedRemoval: true,
            redeemBeforeEmailChange: data.redeemEnabled ? async (ctx) => {
              const redeemPage = await openRedeem({ ...ctx, openSettings });
              for (;;) {
                if (stopped) throw Object.assign(new Error("Stopped."), { code: "STOPPED" });
                const choice = await requestRedeem("redeem_next", { account: data.targetEmail });
                if (choice.status !== "ready" || !/^[A-Z0-9]{6}$/.test(choice.code || "")) {
                  throw new Error("No available code or a previous redemption requires review.");
                }
                let outcome = "unknown";
                try { outcome = await redeem(redeemPage, choice.code, { isStopped: () => stopped }); } catch { /* needs review */ }
                const saved = await requestRedeem("redeem_result", { code: choice.code, outcome });
                if (saved.status !== "saved") throw new Error("Could not save the redemption outcome; review before retrying.");
                if (outcome === "success") return;
                if (outcome !== "full") throw new Error("Redemption result is uncertain; review before continuing.");
              }
            } : undefined,
            onManualCaptcha: ({ isResolved } = {}) => new Promise((resolve, reject) => {
              const requestId = ++id;
              let consecutive = 0;
              let checking = false;
              let monitor;
              const timer = setTimeout(() => {
                if (pendingManual && pendingManual.requestId === requestId) pendingManual = null;
                clearInterval(monitor);
                reject(new Error("Manual CAPTCHA wait timed out."));
              }, 300000);
              const finish = () => { clearTimeout(timer); clearInterval(monitor); pendingManual = null; resolve(); };
              pendingManual = { requestId, resolve: finish, reject: (err) => { clearTimeout(timer); clearInterval(monitor); reject(err); } };
              if (typeof isResolved === "function") {
                monitor = setInterval(async () => {
                  if (checking || !pendingManual || pendingManual.requestId !== requestId) return;
                  checking = true;
                  try {
                    consecutive = await isResolved() ? consecutive + 1 : 0;
                    if (consecutive >= 2 && pendingManual && pendingManual.requestId === requestId) {
                      send({ type: "captcha_auto_resumed", id: requestId });
                      finish();
                    }
                  } catch { consecutive = 0; } finally { checking = false; }
                }, 1000);
              }
              send({ type: "manual_captcha", id: requestId });
            }),
          });
          const vpnIndex = locations.findIndex((location) => location.id === row.vpnLocation);
          result = vpnLost ? { type: "result", status: "needs_review", error: "VPN disconnected during the account attempt." }
            : { type: "result", status: String(row.status || "unknown"), error: sanitiseLog(row.error), vpnConfig: vpnIndex >= 0 ? locations[vpnIndex].file : null };
        } catch (err) {
          result = { type: "result", status: "needs_review", error: vpnLost ? "VPN disconnected during the account attempt." : sanitiseLog(err.message) };
        } finally {
          clearInterval(vpnMonitor);
          if (vpn) {
            try { await vpn.disconnect(); send({ type: "vpn_status", status: "disconnected" }); }
            catch { result = { type: "result", status: "needs_review", error: "VPN cleanup failed; check OpenVPN before continuing." }; }
          }
          send(result || { type: "result", status: "needs_review", error: "No account result was returned." });
          send({ type: "finished" });
        }
      })();
      return promise;
    },
    supplyOtp(data) {
      if (!pendingOtp || data.id !== pendingOtp.requestId) return false;
      const item = pendingOtp;
      pendingOtp = null;
      if (typeof data.code === "string" && /^\d{6}$/.test(data.code)) item.resolve({ code: data.code });
      else item.reject(new Error("No matching verification code was received."));
      return true;
    },
    supplyRedeem(data) {
      if (!pendingRedeem || data.id !== pendingRedeem.requestId) return false;
      const item = pendingRedeem;
      pendingRedeem = null;
      item.resolve(data);
      return true;
    },
    resumeManual(data) {
      if (!pendingManual || data.id !== pendingManual.requestId) return false;
      const item = pendingManual;
      pendingManual = null;
      item.resolve();
      return true;
    },
    async stop() {
      stopped = true;
      cancelPending();
      // The engine checks isStopped and disconnects the VPN in its finally.
      if (promise) await promise;
    },
  };
}

if (require.main === module) {
  const send = (value) => process.stdout.write(JSON.stringify(value) + "\n");
  const input = readline.createInterface({ input: process.stdin });
  const worker = createWorker({
    send,
    makeVpn: (data) => new VpnController({ provider: "proton", user: data.user, pass: data.pass, bin: data.bin }),
    create: createAccount,
  });
  let running = false;
  let shuttingDown = false;
  const stop = async () => {
    if (shuttingDown) return;
    shuttingDown = true;
    await worker.stop();
    input.close();
  };
  input.on("line", (line) => {
    try {
      const data = JSON.parse(line);
      if (data.action === "stop") { void stop(); return; }
      if (data.action === "otp") { worker.supplyOtp(data); return; }
      if (data.action === "redeem_reply") { worker.supplyRedeem(data); return; }
      if (data.action === "manual_resume") { worker.resumeManual(data); return; }
      if (running || !validStart(data)) {
        throw new Error("Invalid account test setup.");
      }
      running = true;
      worker.start(data).finally(() => { input.close(); });
    } catch {
      send({ type: "result", status: "failed", error: "Invalid account test setup." });
      send({ type: "finished" });
      void stop();
    }
  });
  input.on("close", () => { if (!shuttingDown) void stop(); });
}

module.exports = { createWorker, sanitiseLog, validStart };
