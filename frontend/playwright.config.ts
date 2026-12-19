import { defineConfig } from "@playwright/test";

/**
 * E2E gegen ein laufendes Backend mit ausgeliefertem Build (Standard: http://127.0.0.1:8765).
 * Voraussetzung: mindestens ein importiertes Projekt (siehe README, Abschnitt Tests).
 */
export default defineConfig({
  testDir: "e2e",
  timeout: 240_000,
  use: {
    baseURL: process.env.CLIPFORGE_URL ?? "http://127.0.0.1:8765",
    viewport: { width: 1440, height: 900 },
    launchOptions: process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH, args: ["--no-sandbox"] } : {},
    screenshot: "only-on-failure",
  },
  reporter: [["list"]],
});
