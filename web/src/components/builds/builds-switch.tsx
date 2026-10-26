import { Suspense } from "react";
import { headers } from "next/headers";
import { connection } from "next/server";
import { BASELINE_HEADER, parseBaseline, serverAcknowledged } from "@/lib/builds/acknowledged";
import { buildsEnabled } from "@/lib/builds/gate";
import { EnableBuilds } from "./builds-provider";

// The builds gate of a page: a small hole in the otherwise static page, rendered per request
// (`connection()`), so the flag is read when the server runs, never fixed by `next build`. Off, it is
// empty and the page carries no build data. On, it turns the root layout's BuildsProvider on, with
// the publications this server had expired before the page's content was looked up: proxy.ts reads
// them when the request arrives. A page outside the proxy's matcher (a not-found page) has no such
// header and takes what has been expired by now; it shows no document, so nothing can be stale.

async function Switch() {
  await connection();
  if (!buildsEnabled()) return null;
  const baseline = parseBaseline((await headers()).get(BASELINE_HEADER)) ?? Object.fromEntries(serverAcknowledged());
  return <EnableBuilds published={baseline} />;
}

export function BuildsSwitch() {
  return (
    <Suspense fallback={null}>
      <Switch />
    </Suspense>
  );
}
