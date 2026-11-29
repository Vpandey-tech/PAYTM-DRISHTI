// Starts the server exactly as Render does (hosted mode, keys from the environment) and checks access rules,
// then drives the phone view and the dashboard in a real browser. Usage: npm run build && npm run test:hosted
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { chromium } from 'playwright';

const port = 30000 + Math.floor(Math.random() * 20000);
const base = `http://localhost:${port}`;
const server = spawn(process.platform === 'win32' ? 'py' : 'python3', ['-m', 'backend'], {
  env: {
    ...process.env, DRISHTI_HOSTED: '1', PORT: String(port), DRISHTI_ACCESS_KEY: 'admin-key', DRISHTI_PHONE_KEY: 'phone-key',
    DRISHTI_PUBLIC_URL: base, DRISHTI_DATA_DIR: fs.mkdtempSync(path.join(os.tmpdir(), 'drishti-hosted-')),
    SARVAM_API_KEY: '', GEMINI_API_KEY: '', PYTHONDONTWRITEBYTECODE: '1',
  },
  stdio: ['ignore', 'inherit', 'inherit'],
});
const code = async (url, init) => (await fetch(base + url, init)).status;
const pass = (text) => console.log(`PASS  ${text}`);
let browser;
try {
  for (let i = 0; (await code('/api/health').catch(() => 0)) !== 200; i++) {
    assert.ok(i < 80, 'server did not start');
    await new Promise((r) => setTimeout(r, 250));
  }
  assert.equal(await code('/api/state'), 403);
  assert.equal(await code('/'), 200);
  pass('health is public, the page loads, the data needs a key');
  const post = (url, key, body) => code(`${url}?key=${key}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  assert.equal(await post('/api/sim/pay', 'phone-key', { amount_paise: 100 }), 403);
  assert.equal(await post('/api/sim/reset', 'admin-key', {}), 200);
  pass('the phone key cannot reach demo or team controls; the access key can');
  const link = await (await fetch(`${base}/api/phone?key=admin-key`)).json();
  assert.deepEqual(link, { url: `${base}/?view=phone&key=phone-key`, self_signed: false });
  pass('the pairing link points at the public address');

  browser = await chromium.launch({ args: ['--autoplay-policy=no-user-gesture-required'] });
  const laptop = await (await browser.newContext({ viewport: { width: 1366, height: 768 } })).newPage();
  await laptop.goto(`${base}/?key=admin-key`);
  assert.ok(!laptop.url().includes('key='), 'the key must leave the address bar');
  await laptop.getByRole('button', { name: 'Soundbox on a phone' }).click();
  await laptop.getByRole('button', { name: 'Done' }).click();

  const phone = await (await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })).newPage();
  await phone.goto(link.url);
  await phone.getByRole('button', { name: 'साउंडबॉक्स चालू करें' }).click();
  await laptop.getByText('Soundbox is live on the phone').waitFor({ timeout: 15000 });
  pass('the phone paired through the public link and became the Soundbox');

  await laptop.getByRole('button', { name: /payment succeeds/ }).first().click();
  await phone.locator('[data-testid=box-amount]', { hasText: '₹450' }).waitFor({ timeout: 15000 });
  await phone.reload();  // the cookie keeps the phone paired without the key in the address
  await phone.getByRole('button', { name: 'साउंडबॉक्स चालू करें' }).click();
  await phone.getByTestId('care-bar').waitFor();
  pass('the payment was announced on the phone; the phone stays paired after a reload');

  const stranger = await (await browser.newContext()).newPage();
  await stranger.goto(base);
  await stranger.getByText('Open this page with your access link').waitFor();
  pass('a visitor without the key sees only the access message');
  console.log('HOSTED CHECK PASSED');
} finally {
  await browser?.close();
  server.kill();
}
