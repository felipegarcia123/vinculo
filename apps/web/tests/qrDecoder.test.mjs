import assert from "node:assert/strict";
import test from "node:test";
import encodeQR from "qr";
import { decodeQR } from "qr/decode.js";

test("the scanner decoder reads a Vínculo-shaped token from QR pixels", () => {
  const token = "vinculo-demo-token_0123456789abcdefghijklmnopqrstuvwxyz";
  const modules = encodeQR(token, "raw");
  const scale = 6;
  const margin = 4;
  const size = (modules.length + margin * 2) * scale;
  const data = new Uint8ClampedArray(size * size * 4);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const row = Math.floor(y / scale) - margin;
      const col = Math.floor(x / scale) - margin;
      const dark = row >= 0 && col >= 0 && row < modules.length && col < modules.length && modules[row][col];
      const offset = (y * size + x) * 4;
      data[offset] = data[offset + 1] = data[offset + 2] = dark ? 0 : 255;
      data[offset + 3] = 255;
    }
  }
  assert.equal(decodeQR({ width: size, height: size, data }), token);
});
