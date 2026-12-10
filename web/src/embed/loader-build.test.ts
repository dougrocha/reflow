import { expect, test } from "bun:test";
import { buildLoader } from "../../scripts/build-loader";

// The built loader (scripts/build-loader.ts) is what customers run under their own strict CSP, so
// the file must use nothing such a policy blocks.

const code = await buildLoader();

test("uses nothing a CSP without 'unsafe-inline' or 'unsafe-eval' blocks", () => {
  expect(code).not.toMatch(/\beval\s*\(/);
  expect(code).not.toMatch(/\bnew Function\b|\bFunction\s*\(/);
  expect(code).not.toMatch(/\bset(?:Timeout|Interval)\s*\(\s*["'`]/);
  expect(code).not.toMatch(/\.cssText\b/);
  expect(code).not.toMatch(/\.(?:innerHTML|outerHTML)\b|insertAdjacentHTML|document\.write|srcdoc/);
  expect(code).not.toMatch(/createElement\(["']style["']\)/);
  expect(code).not.toMatch(/setAttribute\(["']style["']/);
});
