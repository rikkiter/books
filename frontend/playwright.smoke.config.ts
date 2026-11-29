import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './e2e',
  outputDir: './test-results/smoke',
  testMatch: '**/*.smoke.ts',
  workers: 1,
  timeout: 60000,
  use: { baseURL: 'https://localhost:18443', ignoreHTTPSErrors: true, trace: 'retain-on-failure' },
})
