const fs = require("node:fs");
const read = fs.readFileSync;
fs.readFileSync = function (path, ...rest) {
  if (path === "/proc/net/tcp") throw Object.assign(new Error("EACCES: permission denied, open '/proc/net/tcp'"), { code: "EACCES" });
  return read.call(this, path, ...rest);
};
require("node:module").syncBuiltinESMExports();
