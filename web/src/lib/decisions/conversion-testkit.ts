import { spawnSync } from "node:child_process";
import { cpSync, readFileSync, rmSync } from "node:fs";
import { join } from "node:path";
import { GET, POST } from "@/app/api/decisions/[slug]/route";
import { pythonCmd, reflowCmd, reflowEnv, repo } from "../../../scripts/freshness";
import { makeBuilds, setBuildsForTests } from "../builds/system";
import { storePath } from "../paths";
import type { BuildStore } from "../builds/store";
import type { Runner } from "../builds/runner";
import type { DecisionsAnswer } from "./client";
import { publications, removeRoot, tempRoot } from "./testkit";

const SLUG = "fw9";
const URL_ = `http://localhost:3447/api/decisions/${SLUG}`;
const ctx = { params: Promise.resolve({ slug: SLUG }) } as never;

function reflow(cmd: string[], ...args: string[]) {
  const env = reflowEnv();
  const r = spawnSync(cmd[0]!, [...cmd.slice(1), ...args], {
    cwd: repo, encoding: "utf8", env: { ...env, PYTHONPATH: `${env.PYTHONPATH}:${join(repo, "tests")}` },
  });
  if (r.status !== 0) throw new Error(r.stderr);
}

export const json = (path: string) => JSON.parse(readFileSync(path, "utf8"));

export async function convertedDocument(python: string) {
  const saved = { ...process.env };
  const root = await tempRoot();
  const data = join(root, "data"), out = join(data, SLUG), site = join(root, "docs", SLUG), store = storePath(data, SLUG);
  const publish = () => cpSync(out, site, { recursive: true });
  const pdf = join(root, "a.pdf");
  reflow(pythonCmd, "-c", python, pdf);
  reflow(reflowCmd, "convert", pdf, "-o", out, "--no-page-images", "--decisions", store);
  publish();
  process.env.REFLOW_BUILDS = "1";
  process.env.REFLOW_DATA_ROOT = data;
  setBuildsForTests(makeBuilds({
    store: { publications: publications({}) } as unknown as BuildStore, runner: {} as Runner, docsRoot: join(root, "docs"),
    slugs: () => [SLUG], revalidate: async () => {},
  }));
  const post = (body: unknown) => POST(new Request(URL_, {
    method: "POST", headers: { "content-type": "application/json", host: "localhost:3447", origin: "http://localhost:3447" }, body: JSON.stringify(body),
  }), ctx);
  return {
    out, store, post,
    layout: join(out, "layout", "0001.json"),
    rev: (): string => json(join(site, "manifest.json")).v,
    html: () => readFileSync(join(out, "index.html"), "utf8"),
    read: async () => await (await GET(new Request(URL_, { headers: { host: "localhost:3447" } }), ctx)).json() as DecisionsAnswer,
    decided: async (body: unknown): Promise<string> => {
      const r = await post(body);
      const answer = await r.json();
      if (r.status !== 201) throw new Error(`${r.status} ${JSON.stringify(answer)}`);
      return answer.decision;
    },
    rebuild: () => {
      reflow(reflowCmd, "rerender", out, "--decisions", store);
      publish();
    },
    forget: () => rmSync(store, { force: true }),
    close: async () => {
      setBuildsForTests(undefined);
      process.env = saved;
      await removeRoot(root);
    },
  };
}
