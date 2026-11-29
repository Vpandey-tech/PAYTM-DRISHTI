// LIVE check (uses your .env keys): a phone-sized browser over HTTPS, speaking into the microphone and showing a
// QR code to the camera. Both are simulated with generated media. Usage: npm run build && npm run test:live
import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { chromium } from 'playwright';

const port = 20000 + Math.floor(Math.random() * 10000);
const base = `http://127.0.0.1:${port}`;
const work = fs.mkdtempSync(path.join(os.tmpdir(), 'drishti-live-'));
const shots = path.resolve('screenshots');
fs.mkdirSync(shots, { recursive: true });
const python = process.platform === 'win32' ? 'py' : 'python3';
const env = { ...process.env, DRISHTI_PORT: String(port), DRISHTI_PHONE_PORT: String(port + 1), DRISHTI_DATA_DIR: path.join(work, 'data'), PYTHONDONTWRITEBYTECODE: '1' };

const media = spawnSync(python, ['scripts/make_media.py', path.join(work, 'media')], { env, stdio: 'inherit' });
assert.equal(media.status, 0, 'could not create test media (check SARVAM_API_KEY)');

const server = spawn(python, ['-m', 'backend', '--phone'], { env, stdio: ['ignore', 'pipe', 'inherit'] });
let link = '';
server.stdout.on('data', (d) => { link ||= String(d).match(/https:\/\/\S+/)?.[0] ?? ''; });

const browsers = [];
let phone;
const errors = [];
const voices = [];
const sentences = [];

async function openPhone(clip) {
  const browser = await chromium.launch({
    args: [
      '--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', '--autoplay-policy=no-user-gesture-required',
      `--use-file-for-fake-audio-capture=${path.join(work, 'media', `${clip}.wav`)}`,
      `--use-file-for-fake-video-capture=${path.join(work, 'media', 'camera.y4m')}`,
    ],
  });
  browsers.push(browser);
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, ignoreHTTPSErrors: true, permissions: ['microphone', 'camera'] });
  const page = await context.newPage();
  page.on('pageerror', (e) => errors.push(String(e)));
  page.on('response', (r) => {
    if (!r.url().endsWith('/api/tts')) return;
    voices.push(r.status());
    sentences.push(r.request().postDataJSON().text);
  });
  await page.goto(link);
  await page.getByRole('button', { name: 'साउंडबॉक्स चालू करें' }).click();
  return page;
}

const verdict = (code, timeout = 30000) => phone.locator(`[data-testid=verdict][data-code="${code}"]`).waitFor({ timeout });
const step = (text) => console.log(`PASS  ${text}`);
const spokenAloud = async (words) => {
  for (let i = 0; !sentences.some((s) => s.includes(words)); i++) {
    assert.ok(i < 120, `never spoken: ${words} (spoke: ${sentences.join(' | ')})`);
    await new Promise((r) => setTimeout(r, 250));
  }
};
const post = (url, body) => fetch(base + url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

try {
  for (let i = 0; !link || !(await fetch(`${base}/api/state`).then((r) => r.ok).catch(() => false)); i++) {
    assert.ok(i < 80, 'server did not start');
    await new Promise((r) => setTimeout(r, 250));
  }

  phone = await openPhone('missing');
  await phone.getByRole('button', { name: 'Speak to Drishti' }).click();
  await verdict('NOT_FOUND');
  step('spoke Hindi into the phone microphone: understood, no payment found');
  await verdict('QR_MISMATCH');
  step('camera opened by itself and read the fake sticker without any button');
  await spokenAloud('क्यू आर आपका नहीं');
  step('warned about the sticker out loud in Hindi');
  await phone.screenshot({ path: path.join(shots, 'live-phone-fake-qr.png') });
  await browsers.pop().close();

  phone = await openPhone('alarm');
  await phone.getByRole('button', { name: 'Speak to Drishti' }).click();
  await verdict('SIREN_ON', 40000);
  step('said “अलार्म बजाओ”: siren confirmed by voice and played on the phone');
  await spokenAloud('सावधान! नकली क्यू आर।');
  await phone.screenshot({ path: path.join(shots, 'live-phone-siren.png') });
  await browsers.pop().close();

  await post('/api/sim/reset', {});
  await post('/api/sim/pay', { amount_paise: 120000, kind: 'pending' });
  phone = await openPhone('pending');
  await phone.getByRole('button', { name: /हमेशा सुनें/ }).click();
  await phone.locator('[data-testid=heard]', { hasText: '1200' }).waitFor({ timeout: 40000 });
  await verdict('PENDING');
  await phone.getByTestId('spoken').getByText('थांबा', { exact: false }).waitFor();
  step('hands-free Marathi: heard without a tap and answered in Marathi');
  await spokenAloud('थांबा');
  step('asked about a payment already being watched: answered out loud');
  const announced = phone.waitForResponse((r) => r.url().endsWith('/api/tts') && r.request().postDataJSON().text.includes('पेटीएम') && r.status() === 200, { timeout: 40000 });
  await post('/api/sim/bank', { success: true });
  await phone.locator('[data-testid=box-amount]', { hasText: '₹1,200' }).waitFor({ timeout: 30000 });
  await announced;
  step('bank cleared: the phone Soundbox announced by itself, in a real Marathi voice');
  await phone.screenshot({ path: path.join(shots, 'live-phone-handsfree.png') });
  await phone.waitForTimeout(4000);

  const end = await fetch(`${base}/api/state`).then((r) => r.json());
  assert.equal(end.stats.false, 0);
  assert.ok(voices.includes(200), 'no real Hindi/Marathi voice was returned');
  assert.ok(voices.every((s) => s === 200), `voice failures: ${voices}`);
  step(`real voice returned ${voices.length} times`);
  for (const line of sentences) console.log(`      spoke: ${line}`);
  assert.deepEqual(errors, []);
  console.log('LIVE PHONE CHECK PASSED');
} catch (error) {
  await phone?.screenshot({ path: path.join(shots, 'live-failure.png') }).catch(() => {});
  console.log('HEARD:', await phone?.getByTestId('heard').innerText({ timeout: 1000 }).catch(() => '-'));
  const state = await fetch(`${base}/api/state`).then((r) => r.json()).catch(() => null);
  console.log('CASES:', JSON.stringify(state?.cases.slice(0, 3).map((c) => [c.code, c.steps.map((s) => s.text)])));
  console.log('VOICE STATUS:', voices, 'ERRORS:', errors);
  throw error;
} finally {
  for (const browser of browsers) await browser.close();
  server.kill();
}
