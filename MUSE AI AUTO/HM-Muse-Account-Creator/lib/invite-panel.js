"use strict";

function parseInvitePanel(text) {
  const value = String(text || "");
  if (!/\binvite friends\b/i.test(value)) return null;
  const counts = [...value.matchAll(/\b(\d+)\s+uses?\s+left\b/gi)];
  const codes = [...new Set(value.split(/\r?\n/).map((line) => line.trim()).filter((line) => /^[A-Z0-9]{6}$/.test(line)))];
  if (counts.length !== 1 || codes.length !== 1) return null;
  return { code: codes[0], remaining: Number(counts[0][1]) };
}

module.exports = { parseInvitePanel };
