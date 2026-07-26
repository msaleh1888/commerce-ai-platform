import assert from "node:assert/strict";
import test from "node:test";

import { safeReturnPath } from "../components/SignInForm";


test("sign in accepts only local absolute return paths", () => {
  assert.equal(safeReturnPath("/imports?importId=import_1"), "/imports?importId=import_1");
  assert.equal(safeReturnPath("https://attacker.example"), "/dashboard");
  assert.equal(safeReturnPath("//attacker.example"), "/dashboard");
  assert.equal(safeReturnPath(null), "/dashboard");
});
