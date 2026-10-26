// Runs once when the server starts. When builds are on, it starts the runner, so jobs that were
// queued before a restart run without anyone opening a page (see docs/builds.md).

export async function register(): Promise<void> {
  // The check must wrap the import: Next compiles this file for the edge runtime too, and only
  // removes the import there when it sits inside this exact condition.
  if (process.env.NEXT_RUNTIME === "nodejs") {
    const { startBuildsRunner } = await import("@/lib/builds/system");
    startBuildsRunner();
  }
}
