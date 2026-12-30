import { defineConfig } from "@playwright/test";
import base from "./playwright.config.ts";

// One check against the live API, run by hand. It is kept apart because the free API can be asleep.
export default defineConfig({ ...base, testIgnore: [], testMatch: "real-api.spec.ts", timeout: 180_000 });
