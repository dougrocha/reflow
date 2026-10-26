// r5 probe preload: in the Next *server* process only (dev: start-server.js; prod: `next start`),
// block the event loop for STALL_MS once STALL_TRIGGER exists.
const fs = require("node:fs");
const a1 = process.argv[1] || "";
const isServer = a1.endsWith("/next/dist/server/lib/start-server.js") || (a1.endsWith("/next/dist/bin/next") && process.argv[2] === "start");
if (isServer && process.env.STALL_TRIGGER) {
  const log = (event) => fs.appendFileSync(process.env.STALL_LOG, JSON.stringify({ pid: process.pid, t: Date.now(), event }) + "\n");
  log("server");
  const timer = setInterval(() => {
    if (!fs.existsSync(process.env.STALL_TRIGGER)) return;
    clearInterval(timer);
    log("stall-start");
    const end = Date.now() + Number(process.env.STALL_MS);
    while (Date.now() < end) {}
    log("stall-end");
  }, 20);
  timer.unref();
}
