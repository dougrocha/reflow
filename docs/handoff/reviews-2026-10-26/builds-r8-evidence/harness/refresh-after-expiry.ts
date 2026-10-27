// What an RSC refresh of /docs/fw9 gets around a tag expiry: after a CLI publication and one poll
// (which asks for the expiry), the same refresh request the browser sends is fired at offsets.
import { B1, cliBuild, generation, plan, poll, sleep } from "./lib";
const TREE = "%5B%22%22%2C%7B%22children%22%3A%5B%22(site)%22%2C%7B%22children%22%3A%5B%22docs%22%2C%7B%22children%22%3A%5B%5B%22slug%22%2C%22fw9%22%2C%22d%22%2Cnull%5D%2C%7B%22children%22%3A%5B%22__PAGE__%22%2C%7B%7D%2Cnull%2Cnull%2C49314%5D%7D%2Cnull%2Cnull%2C49254%5D%7D%2Cnull%2Cnull%2C49226%5D%7D%2Cnull%2Cnull%2C49166%5D%7D%2Cnull%2C%22refetch%22%2C49178%5D";
async function refresh(path = "/docs/fw9") {
  const r = await fetch(B1 + path, { headers: { rsc: "1", "next-router-state-tree": TREE }, redirect: "follow" });
  const body = await r.text();
  return `${r.status} ${r.headers.get("content-type") ?? "-"} pp=${r.headers.get("x-nextjs-postponed") ?? "-"} cache=${r.headers.get("x-nextjs-cache") ?? "-"} gen=${body.match(/"generations":\{"fw9":(\d+)\}/)?.[1] ?? "-"} ${body.length}B`;
}
const html = async () => { const r = await fetch(B1 + "/docs/fw9"); const b = await r.text(); return `${r.status} cache=${r.headers.get("x-nextjs-cache") ?? "-"} gen=${b.match(/generations\\":\{\\"fw9\\":(\d+)/)?.[1] ?? "-"}`; };
plan();
await poll(B1);
console.log("before:", await refresh(), "| html", await html());
for (const mode of ["refresh first", "html first"]) {
  cliBuild("fw9");
  console.log(`== ${mode}; published fw9 ${generation("fw9")}`);
  await poll(B1);
  for (const o of [0, 20, 50, 100, 200, 500, 1000, 2000]) {
    await sleep(o === 0 ? 0 : 20);
    if (mode === "html first" && o === 0) console.log("  html", await html());
    console.log(`  +${o}`, await refresh());
  }
}
