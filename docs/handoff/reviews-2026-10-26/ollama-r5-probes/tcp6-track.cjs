// Records (and fails) every fs access to a path naming tcp6.
const fs = require("node:fs");
globalThis.__tcp6 = [];
for (const name of ["readFileSync", "openSync", "existsSync", "accessSync", "statSync", "readFile", "open", "createReadStream"]) {
  const orig = fs[name];
  fs[name] = function (path, ...rest) {
    if (String(path).includes("/proc/") && String(path).includes("tcp6")) {
      globalThis.__tcp6.push(`${name}(${path})`);
      if (name === "existsSync") return false;
      throw Object.assign(new Error(`ENOENT: no such file or directory, '${path}'`), { code: "ENOENT" });
    }
    return orig.call(this, path, ...rest);
  };
}
for (const name of ["readFile", "open", "access", "stat"]) {
  const orig = fs.promises[name];
  fs.promises[name] = function (path, ...rest) {
    if (String(path).includes("/proc/") && String(path).includes("tcp6")) {
      globalThis.__tcp6.push(`promises.${name}(${path})`);
      return Promise.reject(Object.assign(new Error("ENOENT"), { code: "ENOENT" }));
    }
    return orig.call(this, path, ...rest);
  };
}
require("node:module").syncBuiltinESMExports();
