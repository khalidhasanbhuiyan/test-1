"use strict";

// The caller must verify the response appeared after submission. The success
// screen does not show the code, so submittedCode must be captured beforehand.
function classifyRedeemPanel({ text, expectedCode, displayedCode, submittedCode, responseIsFresh } = {}) {
  const expected = String(expectedCode || "").trim().toUpperCase();
  const displayed = String(displayedCode || "").trim().toUpperCase();
  const submitted = String(submittedCode || "").trim().toUpperCase();
  if (responseIsFresh !== true || !/^[A-Z0-9]{6}$/.test(expected)) return "unknown";
  const value = String(text || "");
  if (submitted === expected && /\bcongratulations\b/i.test(value) &&
      /\byour\s+code\s+redemption\s+was\s+successful\s*[.!]?(?=\s|$)/i.test(value)) return "success";
  if (displayed === expected && /\bredeem a code\b/i.test(value) &&
      /\bthis\s+referral\s+code\s+has\s+no\s+remaining\s+uses\s+left\s*[.!]?(?=\s|$)/i.test(value)) return "full";
  return "unknown";
}

module.exports = { classifyRedeemPanel };
