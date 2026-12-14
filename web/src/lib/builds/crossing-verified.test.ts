import { expect, test } from "bun:test";
import { join } from "node:path";
import { nextVersions, pinProblem, readVerified, recheckProblem } from "../../../scripts/crossing/verdict";

// The re-mark (system.ts) depends on how Next compares a mark with an entry's save time, which no unit
// test can see. The crossing check (web/scripts/crossing/crossing-mark.ts) sees it, on the production
// server; this test fails until it has passed on the installed Next (`bun run check:crossing -- --record`).
const web = join(import.meta.dir, "../../..");

test("the crossing check has passed on the Next that web/package.json declares and node_modules holds", () => {
  const { declared, installed } = nextVersions(web);
  const recorded = readVerified(join(web, "scripts/crossing/verified.json"))?.next ?? "none";
  expect(pinProblem(declared, installed) ?? recheckProblem(installed, recorded)).toBeNull();
});
