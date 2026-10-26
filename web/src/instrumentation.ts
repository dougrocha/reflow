// Runs once when the Next server starts. In development it starts the Ollama that "Ask this
// document" talks to, so it is up before the first question (see docs/ask.md).

export async function register(): Promise<void> {
  // The check must wrap the import: Next compiles this file for the edge runtime too, and only
  // removes the import there when it sits inside this exact condition.
  if (process.env.NEXT_RUNTIME === "nodejs") {
    const { startAskOllama } = await import("@/lib/ask");
    startAskOllama();
  }
}
