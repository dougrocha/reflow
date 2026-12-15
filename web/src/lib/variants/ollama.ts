import { ollamaHost } from "@/lib/ask";

const TIMEOUT_MS = 1500;
const TTL_MS = 15_000;

/** The local Ollama server's models that can see images (`/api/tags`, then each one's capabilities
 *  from `/api/show`): the assist steps and the alt text send page crops. [] when it does not answer
 *  quickly. */
async function ollamaModels(): Promise<string[]> {
  const host = ollamaHost(process.env.OLLAMA_HOST);
  try {
    const r = await fetch(`${host}/api/tags`, { signal: AbortSignal.timeout(TIMEOUT_MS) });
    if (!r.ok) return [];
    const body = (await r.json()) as { models?: { name?: unknown }[] };
    const names = (body.models ?? []).map((m) => m.name).filter((n): n is string => typeof n === "string");
    const seeing = await Promise.all(names.map(async (model) => {
      const shown = await fetch(`${host}/api/show`, { method: "POST", body: JSON.stringify({ model }), signal: AbortSignal.timeout(TIMEOUT_MS) });
      const caps = shown.ok ? ((await shown.json()) as { capabilities?: unknown }).capabilities : null;
      return Array.isArray(caps) && caps.includes("vision") ? model : null;
    }));
    return seeing.filter((m): m is string => m !== null).sort();
  } catch {
    return [];
  }
}

/** `load`, remembered for TTL_MS and shared by callers that arrive while it runs: the variants
 *  list and the builds' enqueue check both ask which models are installed, and each answer is
 *  about a second of requests to Ollama. */
function remembered(load: () => Promise<string[]>): () => Promise<string[]> {
  let at = -Infinity;
  let value: string[] = [];
  let loading: Promise<string[]> | undefined;
  return () => {
    if (Date.now() - at < TTL_MS) return Promise.resolve(value);
    loading ??= load().then((models) => {
      value = models;
      at = Date.now();
      return models;
    }).finally(() => { loading = undefined; });
    return loading;
  };
}

/** The vision models installed, as of the last 15 seconds. */
export const installedModels = remembered(ollamaModels);
