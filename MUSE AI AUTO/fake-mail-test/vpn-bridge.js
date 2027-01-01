"use strict";

const fs = require("fs");
const path = require("path");
const readline = require("readline");
const { VpnController } = require("../HM-Muse-Account-Creator/lib/vpn");

function createSession(vpn, emit) {
  let startPromise;
  let stopping = false;
  let timer;
  let stopPromise;
  return {
    start(location) {
      if (startPromise) throw new Error("VPN already started.");
      emit("connecting");
      startPromise = (async () => {
        try {
          await vpn.connect(location);
          if (stopping) return;
          emit("connected");
          timer = setInterval(() => {
            if (!vpn.isConnected()) {
              clearInterval(timer);
              emit("lost");
            }
          }, 1000);
        } catch {
          if (!stopping) emit("failed");
        }
      })();
      return startPromise;
    },
    stop() {
      if (stopPromise) return stopPromise;
      stopping = true;
      clearInterval(timer);
      stopPromise = (async () => {
        await vpn.disconnect();
        if (startPromise) await startPromise;
        await vpn.disconnect();
        emit("stopped");
      })();
      return stopPromise;
    },
  };
}

if (require.main === module) {
  const emit = (status) => process.stdout.write(JSON.stringify({ status }) + "\n");
  const lines = readline.createInterface({ input: process.stdin });
  let session;
  let stopping = false;
  const stop = async () => {
    if (stopping) return;
    stopping = true;
    try {
      if (session) await session.stop();
    } finally {
      lines.close();
    }
  };
  lines.on("line", (line) => {
    try {
      const command = JSON.parse(line);
      if (command.action === "stop") { void stop(); return; }
      if (command.action !== "start" || session || !command.user || !command.pass || !command.bin ||
          typeof command.file !== "string" || path.extname(command.file).toLowerCase() !== ".ovpn" || !fs.statSync(command.file).isFile()) {
        emit("failed");
        void stop();
        return;
      }
      const vpn = new VpnController({ provider: "proton", user: command.user, pass: command.pass, bin: command.bin });
      session = createSession(vpn, (status) => {
        emit(status);
        if (status === "failed" || status === "lost") void stop();
      });
      void session.start({ id: "proton-selected", file: command.file });
    } catch {
      emit("failed");
      void stop();
    }
  });
  lines.on("close", () => { if (!stopping) void stop(); });
}

module.exports = { createSession };
