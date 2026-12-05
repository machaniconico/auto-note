import type { PlaywrightTestConfig } from "@playwright/test";

export default {
  testDir: ".",
  outputDir: "./test-results",
  forbidOnly: true,
  use: {
    browserName: "chromium",
    trace: "retain-on-failure",
  },
} satisfies PlaywrightTestConfig;
