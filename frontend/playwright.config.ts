import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './tests',
  workers: 1,
  use: {
    baseURL: process.env.TRACE_BITE_UI_URL ?? 'http://127.0.0.1:5173',
    channel: process.env.TRACE_BITE_BROWSER_CHANNEL || undefined,
  },
});
