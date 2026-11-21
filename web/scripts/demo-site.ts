// The demo customer page, on a port of its own (docs/embed.md, "Trying it").
//
//   bun scripts/demo-site.ts --port 3401 --reflow http://127.0.0.1:3200
//
// --reflow is reflow's origin, as the browser reaches it (scripts/dev passes it); the page's
// loader script, its CSP and the resolver all use it. The server is bound to 127.0.0.1.
// scripts/dev starts it beside the dev server, with REFLOW_DEMO_ORIGIN set to this server's
// origin on the dev server, which is how the resolver comes to know the `demo` site.

import { exactOrigin } from "../src/embed/protocol";
import { demoResponse } from "../src/demo-site/server";

const args = process.argv.slice(2);
const flag = (name: string): string | undefined => {
  const i = args.indexOf(name);
  return i === -1 ? undefined : args[i + 1];
};
const port = Number(flag("--port"));
const reflowOrigin = exactOrigin(flag("--reflow"));
if (!Number.isInteger(port) || port < 1 || port > 65535 || reflowOrigin === null) {
  console.error("usage: bun scripts/demo-site.ts --port <port> --reflow <reflow origin, e.g. http://127.0.0.1:3200>");
  process.exit(64);
}

const server = Bun.serve({ hostname: "127.0.0.1", port, fetch: (req) => demoResponse(req, { reflowOrigin }) });
console.log(`demo customer page at http://127.0.0.1:${server.port}, reflow at ${reflowOrigin}`);
