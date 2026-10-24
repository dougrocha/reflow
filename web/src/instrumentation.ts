// Runs once when the Next server starts. In development it starts the Ollama that "Ask this
// document" talks to, so it is up before the first question (see docs/ask.md).

export async function register(): Promise<void> {
  if (process.env.NEXT_RUNTIME !== "nodejs") return;
  const { startAskOllama } = await import("@/lib/ask");
  startAskOllama();
}
