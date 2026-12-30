import { existsSync } from "node:fs";
import { defineConfig } from "@playwright/test";

// Some machines come with a browser already installed. Elsewhere, run: npx playwright install chromium
const installed = "/opt/pw-browsers/chromium";
const executablePath = existsSync(installed) ? installed : undefined;

export default defineConfig({
  testDir: "tests",
  testIgnore: "real-api.spec.ts",
  fullyParallel: true,
  forbidOnly: true,
  retries: 0,                 // a test that fails only sometimes is a bug
  reporter: [["list"]],
  use: {
    baseURL: "http://localhost:4173",
    launchOptions: { executablePath },
    timezoneId: "Asia/Kolkata",
    viewport: { width: 1440, height: 900 },
    trace: "off"
  },
  webServer: { command: "npm run build && npm run preview -- --port 4173 --strictPort", url: "http://localhost:4173", reuseExistingServer: false, timeout: 120_000 }
});
