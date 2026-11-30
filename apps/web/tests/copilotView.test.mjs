import assert from "node:assert/strict";
import test from "node:test";
import { appendCopilotTurn, providerNotice, validCopilotQuestion } from "../lib/copilot-view.mjs";

test("question guard rejects blanks, short text, and oversized input", () => {
  assert.equal(validCopilotQuestion("  "), false);
  assert.equal(validCopilotQuestion("ab"), false);
  assert.equal(validCopilotQuestion(" ¿Qué ocurre? "), true);
  assert.equal(validCopilotQuestion("x".repeat(401)), false);
});

test("conversation keeps the latest eight turns", () => {
  const prior = Array.from({ length: 10 }, (_, id) => ({ id }));
  assert.deepEqual(appendCopilotTurn(prior, { id: 10 }).map(turn => turn.id), [3, 4, 5, 6, 7, 8, 9, 10]);
});

test("provider states distinguish unavailable configuration from provider failure", () => {
  assert.match(providerNotice("unconfigured"), /desactivada/);
  assert.match(providerNotice("error"), /no respondió/);
  assert.equal(providerNotice("available"), "");
});
