// Generates docs/screenshots against a throwaway server on port 8766 (offline mock model, fictional data).
import { chromium } from '@playwright/test';
import { spawn } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const py = path.join(root, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const out = path.join(root, 'docs', 'screenshots');
const base = 'http://127.0.0.1:8766';
const server = spawn(py, ['-m', 'uvicorn', 'app.main:get_app', '--factory', '--port', '8766', '--log-level', 'warning'],
  { cwd: root, env: { ...process.env, DEMO_DB: 'data/shots.db', DEMO_RESET: '1', LLM_PROVIDER: 'mock' }, stdio: 'ignore' });
try {
  for (let i = 0; i < 60; i++) { try { if ((await fetch(base + '/api/health')).ok) break; } catch {} await new Promise(r => setTimeout(r, 500)); }
  const browser = await chromium.launch();
  const open = async (ctx, subject) => { const p = await ctx.newPage(); await p.goto(base); await p.locator('.item', { hasText: subject }).first().click(); await p.waitForSelector('[data-testid=trace]'); return p; };

  const desk = await browser.newContext({ viewport: { width: 1366, height: 850 } });
  let p = await open(desk, 'Candle arrived cracked');
  await p.screenshot({ path: path.join(out, 'desktop-inbox.png') });
  await p.locator('.approval').scrollIntoViewIfNeeded();
  await p.screenshot({ path: path.join(out, 'desktop-approval-pending.png') });
  await p.getByRole('button', { name: 'Approve' }).click();
  await p.waitForSelector('.approval.done');
  await p.screenshot({ path: path.join(out, 'desktop-approval-approved.png') });
  p = await open(desk, 'Where is my order');
  await p.locator('[data-testid=trace]').scrollIntoViewIfNeeded();
  await p.evaluate(() => document.querySelector('#detail').scrollTo(0, 300));
  await p.screenshot({ path: path.join(out, 'desktop-trace.png') });
  p = await open(desk, 'URGENT');
  await p.screenshot({ path: path.join(out, 'desktop-injection-escalated.png') });

  const mob = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  const m = await mob.newPage(); await m.goto(base);
  await m.waitForSelector('.item');
  await m.screenshot({ path: path.join(out, 'mobile-inbox.png') });
  await m.locator('.item', { hasText: 'Return a skillet' }).click();
  await m.waitForSelector('.approval');
  await m.screenshot({ path: path.join(out, 'mobile-approval.png') });
  await browser.close();
} finally { server.kill(); }
