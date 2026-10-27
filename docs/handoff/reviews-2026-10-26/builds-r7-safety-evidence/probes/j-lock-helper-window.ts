// Probe J: how long after its spawn does the lock helper (build-process.py lock) still die from a SIGINT?
// It ignores INT/TERM only once Python has started and main() runs. 20 trials per delay.
//   bun /tmp/r7-safety/probes/j-lock-helper-window.ts <export>/web/scripts/build-process.py <lock file>
import { spawn } from "node:child_process";
const [helper, lockFile] = process.argv.slice(2);
const out: Record<string, string> = {};
for (const delay of [0, 5, 10, 15, 20, 30, 40, 60, 100]) {
  let died = 0, locked = 0;
  for (let i = 0; i < 20; i++) {
    const child = spawn("python3", [helper, "lock", lockFile], { stdio: ["pipe", "pipe", "pipe"] });
    let got = false;
    child.stdout.once("data", () => { got = true; });
    const closed = new Promise<number | null>((r) => child.once("close", (code, sig) => r(sig ? -1 : code)));
    await Bun.sleep(delay);
    child.kill("SIGINT");
    await Bun.sleep(150);
    child.stdin.end(); // release, like transaction() does
    const code = await closed;
    if (code !== 0) died++;
    if (got) locked++;
  }
  out[`${delay} ms`] = `${died}/20 died from SIGINT, ${locked}/20 had locked`;
}
console.log(JSON.stringify(out, null, 1));
