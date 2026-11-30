import assert from "node:assert/strict";
import test from "node:test";
import { homeForRole, isCustomerPage } from "../lib/auth-routing.mjs";

test("sends every authenticated role to its Vínculo panel", () => {
  assert.equal(homeForRole("owner"), "/loyalty/owner");
  assert.equal(homeForRole("cashier"), "/loyalty/cashier");
  assert.equal(homeForRole("customer"), "/loyalty");
});

test("unknown roles fail closed to login", () => {
  assert.equal(homeForRole("unexpected"), "/login");
});

test("customer pages include only the discovery and scoped UUID routes", () => {
  const id = "123e4567-e89b-42d3-a456-426614174000";
  assert.equal(isCustomerPage("/loyalty"), true);
  assert.equal(isCustomerPage(`/loyalty/merchant/${id}`), true);
  assert.equal(isCustomerPage(`/loyalty/program/${id}`), true);
  assert.equal(isCustomerPage("/loyalty/owner"), false);
  assert.equal(isCustomerPage("/loyalty/merchant/not-an-id"), false);
  assert.equal(isCustomerPage(`/loyalty/program/${id}/edit`), false);
});
