import { fileURLToPath } from "node:url";

import { defineConfig, devices } from "@playwright/test";
import { defineBddConfig } from "playwright-bdd";

// One run tests one environment (README.md, "For developers"): every Example on the
// resettable app, or with LOCAL_SERVICE=1 the @本機服務 Examples on the local Worker.
// A run that selects no Example fails, because Playwright then finds no tests.
const localService = process.env.LOCAL_SERVICE === "1";
const testDir = defineBddConfig({
  featuresRoot: "features",
  features: "features/*.feature",
  steps: ["features/support/**/*.ts", "features/steps/**/*.ts"],
  outputDir: ".features-gen",
});
const desktop = { ...devices["Desktop Chrome"], locale: "zh-TW", actionTimeout: 10_000 };
const large = { viewport: { width: 1280, height: 900 } };
const phone = { viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true };

export default defineConfig<{ resettable: boolean }>({
  testDir,
  // Every Example shares one app and one running visit, so they run one at a time.
  workers: 1,
  forbidOnly: true,
  timeout: 60_000,
  reporter: [["list"]],
  // The server prints the origin the OS gave it; Playwright puts it in BDD_ORIGIN.
  use: { ...desktop, baseURL: process.env.BDD_ORIGIN },
  projects: localService
    ? [{ name: "local-service", use: { ...large, resettable: false }, grep: /@本機服務/ }]
    : [
        { name: "resettable-desktop", use: { ...large, resettable: true } },
        { name: "resettable-phone", use: { ...phone, resettable: true } },
      ],
  webServer: {
    command: `uv run --locked python tests/bdd/frontend/${localService ? "local_service" : "resettable_server"}.py`,
    cwd: fileURLToPath(new URL("../../..", import.meta.url)),
    env: { PYTHONPATH: "src:tests" },
    wait: { stdout: /Serving on (?<bdd_origin>http:\/\/127\.0\.0\.1:\d+)/ },
    timeout: 240_000,
    // The server stops its own children and deletes its data on SIGTERM.
    gracefulShutdown: { signal: "SIGTERM", timeout: 30_000 },
  },
});
