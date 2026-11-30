import assert from "node:assert/strict";
import test from "node:test";
import { apiErrorMessage } from "../lib/api-error.mjs";

test("keeps concise backend messages for QR states and insufficient balance", () => {
  assert.equal(apiErrorMessage(410, "/loyalty/qr/redemption/consume", { detail: "El código QR venció" }), "El código QR venció");
  assert.equal(apiErrorMessage(409, "/loyalty/qr", { detail: "Todavía no tienes suficientes sellos" }), "Todavía no tienes suficientes sellos");
  assert.equal(apiErrorMessage(409, "/loyalty/demo/cashier/purchase", { detail: "El QR ya fue usado" }), "El QR ya fue usado");
});

test("turns structured QR validation errors into user guidance", () => {
  const detail = [{ loc: ["body", "token"], type: "string_too_short", msg: "String should have at least 24 characters" }];
  assert.match(apiErrorMessage(422, "/loyalty/demo/cashier/purchase", { detail }), /código QR no tiene un formato válido/);
  assert.match(apiErrorMessage(422, "/auth/login", { detail }), /Revisa los datos ingresados/);
});

test("does not expose server errors or technical details", () => {
  assert.equal(apiErrorMessage(500, "/loyalty/me", { detail: "Internal Server Error" }), "No fue posible completar la solicitud. Inténtalo de nuevo.");
  assert.equal(apiErrorMessage(400, "/loyalty/me", { detail: "<pre>trace</pre>" }), "No fue posible completar la solicitud. Inténtalo de nuevo.");
});

test("provides fallbacks for expired, used, and unknown QR codes", () => {
  assert.match(apiErrorMessage(404, "/loyalty/demo/cashier/purchase", null), /No encontramos/);
  assert.match(apiErrorMessage(410, "/loyalty/qr/redemption/consume", null), /venció/);
  assert.match(apiErrorMessage(409, "/loyalty/qr/redemption/consume", null), /ya se utilizó/);
});
