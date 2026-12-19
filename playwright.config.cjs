const { defineConfig } = require('./frontend/node_modules/@playwright/test');
const fs = require('node:fs');
const chrome = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';

module.exports = defineConfig({
  testDir: './tests/browser',
  timeout: 90000,
  expect: { timeout: 15000 },
  workers: 1,
  reporter: 'list',
  outputDir: './test-results',
  use: {
    baseURL: process.env.IQRA_TEST_URL || process.env.FOLIO_TEST_URL || 'http://127.0.0.1:8787',
    viewport: { width: 1440, height: 1050 },
    browserName: 'chromium',
    launchOptions: fs.existsSync(chrome) ? { executablePath: chrome } : {},
    trace: 'retain-on-failure',
  },
});
