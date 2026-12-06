import { defineConfig } from '@playwright/test';
import path from 'node:path';

const py = path.resolve(__dirname, '..', '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');

export default defineConfig({
  testDir: '.',
  testMatch: '*.spec.ts',
  workers: 1,
  fullyParallel: false,
  retries: 0,
  reporter: [['list']],
  use: { baseURL: 'http://127.0.0.1:8765', trace: 'off' },
  webServer: {
    command: `"${py}" -m uvicorn app.main:get_app --factory --port 8765 --log-level warning`,
    cwd: '..',
    url: 'http://127.0.0.1:8765/api/health',
    reuseExistingServer: false,
    timeout: 60_000,
    env: { DEMO_DB: 'data/e2e.db', DEMO_RESET: '1', LLM_PROVIDER: 'mock' },
  },
});
