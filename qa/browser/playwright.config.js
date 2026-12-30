const { defineConfig } = require('@playwright/test');

module.exports = defineConfig({
  testDir: '.',
  timeout: 45_000,
  expect: { timeout: 10_000 },
  retries: 1,
  workers: 1,
  ...(process.env.HDVIA_QA_LOCAL_WEBKIT === '1' && /^http:\/\/127\.0\.0\.1:\d+$/.test(process.env.HDVIA_BASE_URL)
    ? { projects: ['chromium', 'webkit'].map(browserName => ({ name: browserName, use: { browserName } })) }
    : {}),
  reporter: [
    ['line'],
    ['junit', { outputFile: 'test-results/junit.xml' }],
    ['html', { outputFolder: 'playwright-report', open: 'never' }],
  ],
  use: {
    baseURL: process.env.HDVIA_BASE_URL || 'https://hdvia.vn',
    browserName: 'chromium',
    headless: true,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
  },
});
