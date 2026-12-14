import { pollBuilds } from "@/lib/builds/api";

// A page's poll of the builds: the queue and what is published, after starting what can run and
// marking stale what was published since. See @/lib/builds/api.
export const POST = (req: Request) => pollBuilds(req);
