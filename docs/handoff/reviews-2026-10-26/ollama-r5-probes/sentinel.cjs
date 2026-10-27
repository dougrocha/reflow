// Inside the private netns only: listens on 127.0.0.1:11434 and [::1]:11434 and logs every connection.
const net = require("node:net");
const fs = require("node:fs");
const out = process.argv[2];
for (const host of ["127.0.0.1", "::1"]) {
  const s = net.createServer((c) => {
    fs.appendFileSync(out, JSON.stringify({ t: Date.now(), host, from: c.remoteAddress + ":" + c.remotePort }) + "\n");
    c.destroy();
  });
  s.on("error", (e) => fs.appendFileSync(out, JSON.stringify({ host, listenError: e.message }) + "\n"));
  s.listen(11434, host, () => fs.appendFileSync(out, JSON.stringify({ host, listening: 11434 }) + "\n"));
}
setInterval(() => {}, 1 << 30);
