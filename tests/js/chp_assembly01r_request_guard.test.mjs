// CHP-ASSEMBLY-01-R: only the latest request may change the numeric workspace.
// Run: node --experimental-strip-types --test tests/js/chp_assembly01r_request_guard.test.mjs   (Node 22)
import test from "node:test";
import assert from "node:assert/strict";
import {fileURLToPath, pathToFileURL} from "node:url";
import {dirname, join} from "node:path";

const SRC = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "vitrifit2", "web", "src");
const {createRequestGuard} = await import(pathToFileURL(join(SRC, "requestGuard.ts")).href);

test("an input edit makes a pending request stale", () => {
  const g = createRequestGuard();
  const a = g.begin();
  assert.equal(a(), true);
  g.invalidate();
  assert.equal(a(), false);
});

test("out-of-order completion: only the newest request stays current", () => {
  const g = createRequestGuard();
  const first = g.begin(), second = g.begin();
  assert.equal(second(), true);           // the newer one may finish first and apply
  assert.equal(first(), false);           // the older one, finishing later, may not
});

test("a fresh request after an edit is current", () => {
  const g = createRequestGuard();
  g.begin(); g.invalidate();
  const fresh = g.begin();
  assert.equal(fresh(), true);
});

test("guards are independent per workspace", () => {
  const g1 = createRequestGuard(), g2 = createRequestGuard();
  const a = g1.begin(); g2.invalidate();
  assert.equal(a(), true);
});
