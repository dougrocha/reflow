// Loaded into the server of the builds export (NODE_OPTIONS=--require=<this file>), reviewer-style:
// it holds ONE read of fw9's manifest.json, after the bytes were read, while the gate FIFO exists.
// Nothing about the bytes or the cache changes; it widens the interval between a render's read of a
// publication and the saving of the page that read went into, which is where a later publication
// and its mark can overtake it (the Sol review's F1; crossing-mark.ts). The reader signals it has
// reached the gate by writing <gate>.ready; it goes on when the FIFO is released (lib.ts release()).
// Re-armed whenever the gate has been removed.
const promises = require("node:fs/promises");
const fs = require("node:fs");
const R = process.env.R8_ROOT || "/tmp/reflow-r9-sol";
const gate = `${R}/read-gate.fifo`;
const manifest = `${R}/builds/web/public/docs/fw9/manifest.json`;
const realRead = promises.readFile;
let held = false;
promises.readFile = async function (path, ...args) {
  const contents = await realRead.call(this, path, ...args);
  if (!fs.existsSync(gate)) held = false;
  else if (!held && String(path) === manifest) {
    held = true;
    fs.writeFileSync(gate + ".ready", JSON.stringify({ time: Date.now() }));
    await realRead.call(this, gate);
  }
  return contents;
};
