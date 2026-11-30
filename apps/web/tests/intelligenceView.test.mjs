import assert from "node:assert/strict";
import test from "node:test";
import { distribution, filterIntelligenceCards, lifecycleOrder } from "../lib/intelligence-view.mjs";

const cards = [
  { lifecycle: "established", program_id: "a", signals: [{ code: "visit_delay" }],
    opportunities: [{ code: "customer_recovery" }, { code: "reward_available" }] },
  { lifecycle: "new", program_id: "a", signals: [],
    opportunities: [{ code: "first_visit_activation" }] },
  { lifecycle: "established", program_id: "b", signals: [{ code: "usual_pace" }],
    opportunities: [{ code: "reward_available" }] },
];

test("filters combine lifecycle, signal, opportunity, and program without deduplicating cards", () => {
  assert.equal(filterIntelligenceCards(cards, { lifecycle: "established", signal: "visit_delay",
    opportunity: "reward_available", program: "a" }).length, 1);
  assert.equal(filterIntelligenceCards(cards, { signal: "visit_delay", program: "b" }).length, 0);
  assert.equal(filterIntelligenceCards(cards, {}).length, 3);
});

test("lifecycle distribution uses member count as denominator and handles an empty commerce", () => {
  const rows = distribution({ established: 2, new: 1 }, 3, lifecycleOrder);
  assert.equal(rows.length, 4);
  assert.equal(rows[0].count, 2);
  assert.ok(Math.abs(rows[0].percent - 200 / 3) < 1e-10);
  assert.equal(rows.reduce((sum, row) => sum + row.count, 0), 3);
  assert.deepEqual(distribution({}, 0, lifecycleOrder).map(row => row.percent), [0, 0, 0, 0]);
});

test("overlapping opportunities remain distinct card memberships", () => {
  const selected = filterIntelligenceCards(cards, { opportunity: "reward_available" });
  assert.equal(selected.length, 2);
  assert.equal(selected[0].opportunities.length, 2);
});
