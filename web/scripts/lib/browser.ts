import { existsSync } from "node:fs";
import { chromium, type Browser, type LaunchOptions } from "playwright";

/** Launches Chromium: $CHROME_PATH, else /usr/bin/chromium, else Playwright's own. */
export function launchChromium(options: LaunchOptions = {}): Promise<Browser> {
  const executablePath = process.env.CHROME_PATH ?? (existsSync("/usr/bin/chromium") ? "/usr/bin/chromium" : undefined);
  return chromium.launch({ executablePath, ...options });
}
