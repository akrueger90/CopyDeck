import assert from "node:assert/strict";
import test from "node:test";
import { appidFromGameId } from "../src/lib/gameId.ts";

test("Steam games are launched by their appid", () => {
  assert.equal(appidFromGameId("620"), 620);
  assert.equal(appidFromGameId(620), 620);
});

test("shortcuts have the appid in the upper half", () => {
  const appid = 3000000001;
  assert.equal(appidFromGameId(((BigInt(appid) << 32n) | 0x02000000n).toString()), appid);
});
