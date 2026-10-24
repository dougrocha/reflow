// Runs once when the server starts. When builds are on, start the runner so jobs that were queued
// before a restart run without anyone opening the page. See docs/builds.md.
export async function register() {
  if (process.env.NEXT_RUNTIME !== "nodejs") return;
  const { buildsEnabled } = await import("./lib/builds/gate");
  if (!buildsEnabled()) return;
  const { getBuilds } = await import("./lib/builds/system");
  await getBuilds().runner.start();
}
